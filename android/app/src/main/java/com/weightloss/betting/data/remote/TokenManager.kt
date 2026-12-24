package com.weightloss.betting.data.remote

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * 令牌管理器 - 管理 JWT 访问令牌和刷新令牌
 */
@Singleton
class TokenManager @Inject constructor(
    @ApplicationContext private val context: Context
) {
    private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "auth_prefs")
    private val migrationMutex = Mutex()
    private val sessionLock = Any()
    private val sessionMutation = Mutex()
    private var generation = UUID.randomUUID()
    private val identityState = MutableStateFlow<OnlineSessionIdentity?>(null)
    suspend fun observeSessionIdentity(): StateFlow<OnlineSessionIdentity?> {
        migrateLegacyStorageIfNeeded()
        return identityState
    }
    private var loginAttempt = UUID.randomUUID()
    private var migrationChecked = false
    private val encryptedPreferences: SharedPreferences by lazy {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context,
            "encrypted_auth_prefs",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }
    
    companion object {
        private const val TAG = "TokenManager"
        private val ACCESS_TOKEN_KEY = stringPreferencesKey("access_token")
        private val REFRESH_TOKEN_KEY = stringPreferencesKey("refresh_token")
        private val USER_ID_KEY = stringPreferencesKey("user_id")
        private val PENDING_CHARGE_KEY = stringPreferencesKey("pending_charge_transaction_id")
    }
    
    suspend fun beginLogin(): UUID {
        migrateLegacyStorageIfNeeded()
        return synchronized(sessionLock) { UUID.randomUUID().also { loginAttempt = it } }
    }

    suspend fun isLoginAttemptCurrent(attempt: UUID): Boolean =
        synchronized(sessionLock) { loginAttempt == attempt }

    suspend fun installLogin(attempt: UUID, accessToken: String, refreshToken: String, userId: String): Boolean {
        migrateLegacyStorageIfNeeded()
        return sessionMutation.withLock { synchronized(sessionLock) {
            if (loginAttempt != attempt || userId.isBlank() || accessToken.isBlank() || refreshToken.isBlank())
                return@synchronized false
            generation = UUID.randomUUID()
            writeTokensLocked(accessToken, refreshToken, userId)
            identityState.value = snapshotLocked()?.identity
            true
        } }
    }

    private fun writeTokensLocked(access: String, refresh: String, owner: String) {
        encryptedPreferences.edit().apply {
            putString(ACCESS_TOKEN_KEY.name, access)
            putString(REFRESH_TOKEN_KEY.name, refresh)
            putString(USER_ID_KEY.name, owner)
            apply()
        }
    }

    private fun snapshotLocked(): OnlineSessionSnapshot? {
        val values = encryptedPreferences.all
        val owner = (values[USER_ID_KEY.name] as? String)?.takeIf { it.isNotBlank() } ?: return null
        val access = (values[ACCESS_TOKEN_KEY.name] as? String)?.takeIf { it.isNotBlank() } ?: return null
        val refresh = (values[REFRESH_TOKEN_KEY.name] as? String)?.takeIf { it.isNotBlank() } ?: return null
        return OnlineSessionSnapshot(OnlineSessionIdentity(owner, generation), access, refresh)
    }

    suspend fun onlineSession(): OnlineSessionSnapshot? {
        migrateLegacyStorageIfNeeded()
        return synchronized(sessionLock) { snapshotLocked() }
    }

    suspend fun isCurrent(identity: OnlineSessionIdentity): Boolean =
        onlineSession()?.identity == identity

    suspend fun withCurrentSession(identity: OnlineSessionIdentity, action: suspend () -> Unit): Boolean {
        migrateLegacyStorageIfNeeded()
        return sessionMutation.withLock {
            if (!isCurrent(identity)) return@withLock false
            action()
            true
        }
    }

    suspend fun storeRefresh(started: OnlineSessionSnapshot, access: String, refresh: String, owner: String): Boolean {
        migrateLegacyStorageIfNeeded()
        return sessionMutation.withLock { synchronized(sessionLock) {
            val current = snapshotLocked() ?: return@synchronized false
            if (!started.matchesRefresh(current) || owner != started.identity.owner || access.isBlank() || refresh.isBlank())
                return@synchronized false
            writeTokensLocked(access, refresh, owner)
            true
        } }
    }

    suspend fun clearIfCurrent(started: OnlineSessionSnapshot): Boolean {
        migrateLegacyStorageIfNeeded()
        return sessionMutation.withLock { synchronized(sessionLock) {
            if (snapshotLocked()?.let(started::matchesRefresh) != true) return@synchronized false
            clearTokensLocked(invalidateAttempt = false)
            true
        } }
    }

    suspend fun endSessionForLogout(expected: OnlineSessionIdentity? = null): EndedSession? {
        migrateLegacyStorageIfNeeded()
        return sessionMutation.withLock { synchronized(sessionLock) {
            if (expected != null && snapshotLocked()?.identity != expected) return@synchronized null
            val refresh = encryptedPreferences.getString(REFRESH_TOKEN_KEY.name, null)
            clearTokensLocked()
            EndedSession(refresh, generation)
        } }
    }

    fun logoutStillCurrent(ended: EndedSession): Boolean =
        synchronized(sessionLock) { generation == ended.generation }

    suspend fun getAccessToken(): String? {
        migrateLegacyStorageIfNeeded()
        val token = synchronized(sessionLock) { encryptedPreferences.getString(ACCESS_TOKEN_KEY.name, null) }
        Log.d(TAG, "Retrieved access token: ${if (token.isNullOrEmpty()) "EMPTY" else "EXISTS"}")
        return token
    }
    
    suspend fun getRefreshToken(): String? {
        migrateLegacyStorageIfNeeded()
        val token = synchronized(sessionLock) { encryptedPreferences.getString(REFRESH_TOKEN_KEY.name, null) }
        Log.d(TAG, "Retrieved refresh token: ${if (token.isNullOrEmpty()) "EMPTY" else "EXISTS"}")
        return token
    }
    
    suspend fun getUserId(): String? {
        migrateLegacyStorageIfNeeded()
        val userId = synchronized(sessionLock) { encryptedPreferences.getString(USER_ID_KEY.name, null) }
        Log.d(TAG, "Retrieved user ID: ${if (userId.isNullOrEmpty()) "EMPTY" else "EXISTS"}")
        return userId
    }
    
    suspend fun clearTokens() {
        migrateLegacyStorageIfNeeded()
        sessionMutation.withLock { synchronized(sessionLock) { clearTokensLocked() } }
    }

    private fun clearTokensLocked(invalidateAttempt: Boolean = true) {
        generation = UUID.randomUUID()
        if (invalidateAttempt) loginAttempt = UUID.randomUUID()
        encryptedPreferences.edit().apply {
            remove(ACCESS_TOKEN_KEY.name)
            remove(REFRESH_TOKEN_KEY.name)
            remove(USER_ID_KEY.name)
            apply()
        }
        identityState.value = null
    }

    suspend fun savePendingCharge(transactionId: String) {
        migrateLegacyStorageIfNeeded()
        encryptedPreferences.edit().putString(PENDING_CHARGE_KEY.name, transactionId).apply()
    }

    suspend fun getPendingCharge(): String? {
        migrateLegacyStorageIfNeeded()
        return encryptedPreferences.getString(PENDING_CHARGE_KEY.name, null)
    }

    suspend fun clearPendingCharge() {
        migrateLegacyStorageIfNeeded()
        encryptedPreferences.edit().remove(PENDING_CHARGE_KEY.name).apply()
    }

    /** 一次性迁移旧 DataStore，避免升级后让已有用户被迫重新登录。 */
    private suspend fun migrateLegacyStorageIfNeeded() {
        if (migrationChecked) return
        migrationMutex.withLock {
            if (migrationChecked) return
            val legacy = context.dataStore.data.first()
            val encryptedEditor = encryptedPreferences.edit()
            if (!encryptedPreferences.contains(ACCESS_TOKEN_KEY.name)) {
                legacy[ACCESS_TOKEN_KEY]?.let { encryptedEditor.putString(ACCESS_TOKEN_KEY.name, it) }
            }
            if (!encryptedPreferences.contains(REFRESH_TOKEN_KEY.name)) {
                legacy[REFRESH_TOKEN_KEY]?.let { encryptedEditor.putString(REFRESH_TOKEN_KEY.name, it) }
            }
            if (!encryptedPreferences.contains(USER_ID_KEY.name)) {
                legacy[USER_ID_KEY]?.let { encryptedEditor.putString(USER_ID_KEY.name, it) }
            }
            if (!encryptedPreferences.contains(PENDING_CHARGE_KEY.name)) {
                legacy[PENDING_CHARGE_KEY]?.let { encryptedEditor.putString(PENDING_CHARGE_KEY.name, it) }
            }
            // Complete the encrypted write before deleting the legacy file.
            encryptedEditor.commit()
            if (legacy.asMap().isNotEmpty()) context.dataStore.edit { it.clear() }
            synchronized(sessionLock) { identityState.value = snapshotLocked()?.identity }
            migrationChecked = true
        }
    }
}


// Generation is process-local; existing encrypted keys and persisted values stay unchanged.
data class OnlineSessionIdentity(val owner: String, val generation: UUID)
class OnlineSessionSnapshot(val identity: OnlineSessionIdentity, val accessToken: String, val refreshToken: String) {
    fun matchesRefresh(current: OnlineSessionSnapshot): Boolean =
        identity == current.identity && refreshToken == current.refreshToken
}
class EndedSession(val refreshToken: String?, val generation: UUID)
class OnlineRequestBinding(val identity: OnlineSessionIdentity?)
fun isPublicAuthPath(path: String): Boolean =
    path in setOf("/api/auth/login", "/api/auth/register", "/api/auth/google",
        "/api/auth/refresh", "/api/auth/logout", "/api/auth/handoff/redeem")
