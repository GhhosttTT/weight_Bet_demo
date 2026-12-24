package com.weightloss.betting.data.local

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import com.weightloss.betting.data.local.dao.OfflineCheckInDao
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import com.weightloss.betting.data.remote.*
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.Date
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class OfflineSyncService @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dao: OfflineCheckInDao,
    private val transport: OfflineCheckInTransport,
    private val tokenManager: TokenManager,
    private val cacheManager: CacheManager
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val mutex = Mutex()
    private val activeEvent = MutableStateFlow<ActiveOfflineEvent?>(null)
    private val connectivityManager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    // Both identity and network edges feed one bounded automatic worker. The identity
    // is captured at the edge, never replaced with a later caller's credentials.
    private val automatic = Channel<OnlineSessionIdentity>(Channel.CONFLATED)
    private val triggerLock = Any()
    private var observedIdentity: OnlineSessionIdentity? = null
    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            synchronized(triggerLock) { observedIdentity?.let { automatic.trySend(it) } }
        }
    }
    init {
        connectivityManager.registerNetworkCallback(NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), networkCallback)
        scope.launch {
            for (identity in automatic) {
                // No automatic retry on error. A later genuine edge may select only
                // untouched pending rows, never a previously claimed attempt.
                try { syncPendingCheckIns(identity) }
                catch (cancelled: CancellationException) { throw cancelled }
                catch (_: Exception) { /* retain persisted state; wait for a new edge */ }
            }
        }
        scope.launch {
            tokenManager.observeSessionIdentity().collect { identity ->
                synchronized(triggerLock) {
                    observedIdentity = identity
                    if (identity != null && isNetworkAvailable()) automatic.trySend(identity)
                }
            }
        }
    }
    fun isNetworkAvailable(): Boolean {
        val network = connectivityManager.activeNetwork ?: return false
        return connectivityManager.getNetworkCapabilities(network)
            ?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
    }
    suspend fun addOfflineCheckIn(userId: String, planId: String, weight: Double, checkInDate: Date,
        checkInDay: String, photoUrl: String?, note: String?, expected: OnlineSessionIdentity? = null): Long? {
        val identity = tokenManager.onlineSession()?.identity?.takeIf { it.owner == userId && (expected == null || it == expected) } ?: return null
        var id: Long? = null
        tokenManager.withCurrentSession(identity) {
            id = dao.insertOfflineCheckIn(OfflineCheckInEntity(userId = identity.owner,
                planId = planId, weight = weight, checkInDate = checkInDate, photoUrl = photoUrl,
                note = note, createdAt = Date(), syncStatus = "pending", syncAttempts = 0, checkInDay = checkInDay))
        }
        return id
    }
    @OptIn(ExperimentalCoroutinesApi::class)
    fun observePendingCount(): Flow<Int> = flow {
        emitAll(tokenManager.observeSessionIdentity().flatMapLatest { identity ->
            if (identity == null) flowOf(0) else dao.observePendingCount(identity.owner)
                .map { if (tokenManager.isCurrent(identity)) it else 0 }
        }.buffer(0))
    }
    @OptIn(ExperimentalCoroutinesApi::class)
    fun getOfflineCheckIns(): Flow<List<OfflineCheckInEntity>> = flow {
        emitAll(tokenManager.observeSessionIdentity().flatMapLatest { identity ->
            if (identity == null) flowOf(emptyList()) else dao.getOfflineCheckInsByUser(identity.owner)
                .map { if (tokenManager.isCurrent(identity)) it else emptyList() }
        }.buffer(0))
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    fun observeHistory(): Flow<OfflineHistorySnapshot> = flow {
        emitAll(tokenManager.observeSessionIdentity().flatMapLatest { identity ->
            if (identity == null) flowOf(OfflineHistorySnapshot(null, emptyList()))
            else combine(dao.getOfflineCheckInsByUser(identity.owner), activeEvent) { rows, active ->
                if (tokenManager.isCurrent(identity)) OfflineHistorySnapshot(identity, rows.mapNotNull { offlineHistoryRow(it, identity, active) })
                else OfflineHistorySnapshot(null, emptyList())
            }
        }.buffer(0))
    }

    private suspend fun transition(row: OfflineCheckInEntity, day: String, state: String,
        attempts: Int, previousAttempt: Date?, next: String, nextAttempts: Int,
        attempt: Date, error: String?) =
        dao.transition(row.localId, row.userId, row.planId, day, row.weight, row.checkInDate,
            row.createdAt, row.note, row.photoUrl, state, attempts, previousAttempt, next, nextAttempts, attempt, error)

    suspend fun syncPendingCheckIns(): SyncResult {
        // Capture before waiting on the shared lock: a queued manual trigger cannot become B's trigger.
        val identity = tokenManager.onlineSession()?.identity ?: return SyncResult(false, 0, 0, "未登录")
        return syncPendingCheckIns(identity)
    }

    private suspend fun syncPendingCheckIns(identity: OnlineSessionIdentity): SyncResult {
        return mutex.withLock {
            if (!isNetworkAvailable() || !tokenManager.isCurrent(identity))
                return@withLock SyncResult(false, 0, 0, "同步不可用")
            var synced = 0
            var failed = 0
            for (row in dao.getPendingCheckIns(identity.owner)) {
                val day = row.checkInDay ?: continue
                if (row.userId != identity.owner || row.syncStatus != "pending" || row.syncAttempts != 0) continue
                val attempt = Date()
                var claimed = false
                if (!tokenManager.withCurrentSession(identity) {
                    claimed = transition(row, day, "pending", 0, row.lastSyncAttempt, "syncing", 1, attempt, null) == 1
                }) break
                if (!claimed) continue
                activeEvent.value = ActiveOfflineEvent(identity, row.localId)
                val receipt = try { transport.upload(identity, row) }
                    catch (e: CancellationException) { throw e }
                    catch (_: Exception) { null }
                    finally { activeEvent.value = null }
                val confirmed = receipt != null && exactOfflineReceipt(receipt.status, receipt.body, row)
                if (!tokenManager.withCurrentSession(identity) {
                    val updated = transition(row, day, "syncing", 1, attempt,
                        if (confirmed) "synced" else "failed", 1, attempt,
                        if (confirmed) null else "同步结果待确认")
                    if (updated == 1 && confirmed) {
                        // Cache only a real server result, never the temporary offline object.
                        receipt?.checkIn?.takeIf { it.id.isNotBlank() && it.userId == identity.owner && it.planId == row.planId }
                            ?.let { cacheManager.cacheCheckIn(it) }
                        dao.deleteConfirmed(row.localId, row.userId, row.planId, day, row.weight,
                            row.checkInDate, row.createdAt, row.note, row.photoUrl, attempt)
                        synced++
                    } else { failed++ }
                }) return@withLock SyncResult(false, 0, 0, "登录会话已变更")
            }
            var remaining = 0
            if (!tokenManager.withCurrentSession(identity) { remaining = dao.observePendingCount(identity.owner).first() })
                SyncResult(false, 0, 0, "登录会话已变更")
            else SyncResult(remaining == 0 && failed == 0, synced, failed,
                "本轮确认 ${synced} 条，仍有 ${remaining} 条未同步")
        }
    }
    suspend fun manualSync() = syncPendingCheckIns()
    fun release() {
        try { connectivityManager.unregisterNetworkCallback(networkCallback) }
        finally { automatic.close(); scope.cancel() }
    }
}

data class SyncResult(val success: Boolean, val syncedCount: Int, val failedCount: Int, val message: String)
