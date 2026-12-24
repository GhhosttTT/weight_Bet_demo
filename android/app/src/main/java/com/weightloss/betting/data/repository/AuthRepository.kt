package com.weightloss.betting.data.repository

import com.weightloss.betting.data.model.*
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.OnlineSessionSnapshot
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import com.weightloss.betting.data.remote.NetworkException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import javax.inject.Inject
import javax.inject.Singleton

/**
 * 认证 Repository - 处理用户认证相关的数据操作
 */
@Singleton
class AuthRepository @Inject constructor(
    private val apiService: ApiService,
    private val tokenManager: TokenManager
) : BaseRepository() {
    
    private val refreshLock = Mutex()

    private fun sessionChanged() = NetworkResult.Error(NetworkException.NetworkError("登录会话已变更，请重试"))

    private suspend fun authenticate(call: suspend () -> NetworkResult<AuthResult>): NetworkResult<AuthResult> {
        val attempt = tokenManager.beginLogin()
        val result = call()
        return when (result) {
            is NetworkResult.Success -> if (tokenManager.installLogin(attempt, result.data.accessToken,
                result.data.refreshToken, result.data.userId)) result else sessionChanged()
            else -> if (tokenManager.isLoginAttemptCurrent(attempt)) result else sessionChanged()
        }
    }

    suspend fun register(request: RegisterRequest): NetworkResult<AuthResult> =
        authenticate { safeApiCall { apiService.register(request) } }

    suspend fun login(request: LoginRequest): NetworkResult<AuthResult> =
        authenticate { safeApiCall { apiService.login(request) } }

    suspend fun redeemHandoff(code: String): NetworkResult<AuthResult> =
        authenticate { safeApiCall { apiService.redeemHandoff(HandoffRedeemRequest(code)) } }

    suspend fun getPendingActions(): NetworkResult<PendingActionsResponse> =
        safeApiCall { apiService.getPendingActions() }

    suspend fun googleLogin(idToken: String, nonce: String, referralCode: String? = null, growthSource: String? = null, growthCampaign: String? = null): NetworkResult<AuthResult> {
        val request = GoogleLoginRequest(idToken = idToken, nonce = nonce, referralCode = referralCode, growthSource = growthSource, growthCampaign = growthCampaign)
        return authenticate { safeApiCall { apiService.googleLogin(request) } }
    }

    suspend fun recordRegisterStarted(referralCode: String, anonymousId: String, growthSource: String = "android_register", growthCampaign: String? = null): NetworkResult<Map<String, String>> {
        return safeApiCall {
            apiService.recordPublicGrowthEvent(
                mapOf(
                    "event_name" to "register_started",
                    "referral_code" to referralCode,
                    "anonymous_id" to anonymousId,
                    "source" to growthSource,
                    "campaign" to (growthCampaign ?: ""),
                )
            )
        }
    }
    
    suspend fun onlineSession() = tokenManager.onlineSession()
    suspend fun isCurrent(identity: OnlineSessionIdentity) = tokenManager.isCurrent(identity)

    suspend fun refreshFor(started: OnlineSessionSnapshot): Boolean = refreshLock.withLock {
        val current = tokenManager.onlineSession() ?: return@withLock false
        if (current.identity != started.identity) return@withLock false
        // Another request rotated this same login while we waited.
        if (!started.matchesRefresh(current)) return@withLock true
        when (val result = safeApiCall { apiService.refreshToken(RefreshTokenRequest(started.refreshToken)) }) {
            is NetworkResult.Success -> tokenManager.storeRefresh(started,
                result.data.accessToken, result.data.refreshToken, result.data.userId)
            is NetworkResult.Error -> {
                tokenManager.clearIfCurrent(started)
                false
            }
            NetworkResult.Loading -> false
        }
    }

    suspend fun logout(expected: OnlineSessionIdentity? = null): Boolean {
        val ended = tokenManager.endSessionForLogout(expected) ?: return false
        ended.refreshToken?.let { safeApiCall { apiService.logout(RefreshTokenRequest(it)) } }
        return tokenManager.logoutStillCurrent(ended)
    }
}
