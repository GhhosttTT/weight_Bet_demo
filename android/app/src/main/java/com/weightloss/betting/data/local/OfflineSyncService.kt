package com.weightloss.betting.data.local

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import com.weightloss.betting.data.local.dao.OfflineCheckInDao
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import com.weightloss.betting.data.model.CreateCheckInRequest
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.repository.BaseRepository
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.Calendar
import java.util.Date
import java.text.SimpleDateFormat
import java.util.Locale
import javax.inject.Inject
import javax.inject.Singleton

/**
 * 离线同步服务
 * 负责管理离线打卡队列和网络恢复时的自动同步
 */
@Singleton
class OfflineSyncService @Inject constructor(
    @ApplicationContext private val context: Context,
    private val offlineCheckInDao: OfflineCheckInDao,
    private val apiService: ApiService,
    private val cacheManager: CacheManager,
    private val tokenManager: TokenManager
) : BaseRepository() {
    
    private val syncGate = CheckInSyncGate()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val connectivityManager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    
    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            // 网络恢复时自动同步
            scope.launch {
                syncPendingCheckIns()
            }
        }
    }
    
    init {
        // 注册网络状态监听
        val networkRequest = NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .build()
        connectivityManager.registerNetworkCallback(networkRequest, networkCallback)
    }
    
    /**
     * 检查网络连接状态
     */
    fun isNetworkAvailable(): Boolean {
        val network = connectivityManager.activeNetwork ?: return false
        val capabilities = connectivityManager.getNetworkCapabilities(network) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }
    
    /**
     * 添加离线打卡到队列
     */
    suspend fun addOfflineCheckIn(
        userId: String,
        planId: String,
        weight: Double,
        checkInDate: Date,
        photoUrl: String?,
        note: String?
    ): Boolean {
        val offlineCheckIn = OfflineCheckInEntity(
            userId = userId,
            planId = planId,
            weight = weight,
            checkInDate = checkInDate,
            photoUrl = photoUrl,
            note = note,
            createdAt = Date(),
            syncStatus = "pending",
            syncAttempts = 0
        )
        val day = Calendar.getInstance().apply {
            time = checkInDate
            set(Calendar.HOUR_OF_DAY, 0)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        val startMillis = day.timeInMillis
        day.add(Calendar.DAY_OF_YEAR, 1)
        return offlineCheckInDao.enqueueOnceForDay(offlineCheckIn, startMillis, day.timeInMillis)
    }
    
    /**
     * 观察待同步的打卡数量
     */
    fun observePendingCount(): Flow<Int> = flow {
        val userId = tokenManager.getUserId()
        if (userId == null) emit(0) else emitAll(offlineCheckInDao.observePendingCount(userId))
    }
    
    /**
     * 同步所有待同步的打卡记录
     */
    suspend fun syncPendingCheckIns(): SyncResult = syncGate.run { syncQueue() }

    private suspend fun syncQueue(expectedUserId: String? = null): SyncResult {
        if (!isNetworkAvailable()) {
            return SyncResult(
                success = false,
                syncedCount = 0,
                failedCount = 0,
                message = "网络不可用"
            )
        }
        
        val userId = tokenManager.getUserId()
            ?: return SyncResult(false, 0, 0, "请重新登录")
        if (expectedUserId != null && expectedUserId != userId) {
            return SyncResult(false, 0, 0, "登录状态已变更，请重新登录")
        }
        offlineCheckInDao.recoverInterruptedCheckIns(userId)
        val pendingCheckIns = offlineCheckInDao.getPendingCheckIns(userId)
        var syncedCount = 0
        var failedCount = 0
        
        for (offlineCheckIn in pendingCheckIns) {
            if (tokenManager.getUserId() != userId) {
                return SyncResult(false, syncedCount, failedCount, "登录状态已变更，请重试")
            }
            // 更新同步状态为 syncing
            offlineCheckInDao.updateOfflineCheckIn(
                offlineCheckIn.copy(
                    syncStatus = "syncing",
                    lastSyncAttempt = Date()
                )
            )
            
            // 尝试同步
            val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
            val request = CreateCheckInRequest(
                planId = offlineCheckIn.planId,
                weight = offlineCheckIn.weight,
                checkInDate = dateFormat.format(offlineCheckIn.checkInDate),
                note = offlineCheckIn.note,
                userId = offlineCheckIn.userId
            )
            
            when (val result = safeApiCall { apiService.createCheckIn(request) }) {
                is NetworkResult.Success -> {
                    // 同步成功
                    offlineCheckInDao.updateOfflineCheckIn(
                        offlineCheckIn.copy(
                            syncStatus = "synced",
                            lastSyncAttempt = Date()
                        )
                    )
                    
                    // 缓存同步后的打卡记录
                    cacheManager.cacheCheckIn(result.data)
                    
                    syncedCount++
                }
                is NetworkResult.Error -> {
                    if (tokenManager.getUserId() != userId ||
                        result.exception is NetworkException.UnauthorizedError
                    ) {
                        offlineCheckInDao.updateOfflineCheckIn(offlineCheckIn.copy(syncStatus = "pending"))
                        return SyncResult(false, syncedCount, failedCount, "登录状态已变更，请重新登录后补传")
                    }
                    val error = result.exception
                    val rejected = error is NetworkException.ValidationError ||
                        (error is NetworkException.ServerError && error.code in listOf(400, 403, 404, 409, 410))
                    val newAttempts = offlineCheckIn.syncAttempts + 1
                    val newStatus = when {
                        rejected -> "rejected"
                        newAttempts >= 3 -> "failed"
                        else -> "pending"
                    }
                    val message = when (error) {
                        is NetworkException.ValidationError -> "日期或提交数据不被接受，请核对计划与打卡记录。"
                        is NetworkException.ServerError -> if (rejected) {
                            error.message?.takeIf { it.isNotBlank() } ?: "服务器未接受这条打卡"
                        } else "服务器暂时不可用，记录仍保存在本机"
                        else -> error.message
                    }
                    offlineCheckInDao.updateOfflineCheckIn(
                        offlineCheckIn.copy(
                            syncStatus = newStatus,
                            syncAttempts = newAttempts,
                            lastSyncAttempt = Date(),
                            errorMessage = message
                        )
                    )
                    failedCount++
                }
                is NetworkResult.Loading -> {
                    // 不应该发生
                }
            }
        }
        
        // 清理已同步的记录
        offlineCheckInDao.deleteSyncedCheckIns()
        
        return SyncResult(
            success = failedCount == 0,
            syncedCount = syncedCount,
            failedCount = failedCount,
            message = if (failedCount == 0) {
                "同步成功: $syncedCount 条记录"
            } else {
                "同步完成: $syncedCount 条成功, $failedCount 条失败"
            }
        )
    }
    
    /**
     * 手动触发同步
     */
    suspend fun manualSync(): SyncResult = syncGate.run {
        val userId = tokenManager.getUserId()
            ?: return@run SyncResult(false, 0, 0, "请重新登录")
        if (!isNetworkAvailable()) return@run SyncResult(false, 0, 0, "仍未联网，记录保存在本机")
        offlineCheckInDao.retryTransientFailures(userId)
        syncQueue(expectedUserId = userId)
    }
    
    /**
     * 获取用户的离线打卡记录
     */
    fun getOfflineCheckIns(userId: String): Flow<List<OfflineCheckInEntity>> {
        return offlineCheckInDao.getOfflineCheckInsByUser(userId)
    }
    
    /**
     * 清除所有离线记录
     */
    suspend fun clearOfflineQueue() {
        offlineCheckInDao.deleteAll()
    }
    
    /**
     * 释放资源
     */
    fun release() {
        connectivityManager.unregisterNetworkCallback(networkCallback)
    }
}

/**
 * 同步结果
 */
data class SyncResult(
    val success: Boolean,
    val syncedCount: Int,
    val failedCount: Int,
    val message: String
)

// 手动同步和网络恢复共享同一个入口；后到者必须等前一轮结束再读取队列。
internal class CheckInSyncGate {
    private val mutex = Mutex()

    suspend fun <T> run(block: suspend () -> T): T = mutex.withLock { block() }
}
