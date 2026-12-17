package com.weightloss.betting.data.repository

import android.util.Log
import com.weightloss.betting.data.local.RecommendationCacheManager
import com.weightloss.betting.data.model.RecommendationResponse
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.TokenManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.security.MessageDigest
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class RecommendationRepository @Inject constructor(
    private val apiService: ApiService,
    private val cacheManager: RecommendationCacheManager,
    private val tokenManager: TokenManager
) : BaseRepository() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private suspend fun sessionKey(): String? =
        tokenManager.getAccessToken()?.takeIf { it.isNotBlank() }?.let {
            MessageDigest.getInstance("SHA-256").digest(it.toByteArray())
                .joinToString("") { byte -> "%02x".format(byte.toInt() and 0xff) }
        }

    suspend fun getRecommendation(useCache: Boolean = true): NetworkResult<RecommendationResponse> {
        val session = sessionKey()
        if (useCache && session != null) {
            cacheManager.get(session)?.let { return NetworkResult.Success(it) }
        }
        return storeForSession(session, safeApiCall { apiService.getRecommendation(useCache) })
    }

    suspend fun refreshRecommendation(): NetworkResult<RecommendationResponse> {
        val session = sessionKey()
        return storeForSession(session, safeApiCall { apiService.refreshRecommendation() })
    }

    private suspend fun storeForSession(
        session: String?,
        result: NetworkResult<RecommendationResponse>
    ): NetworkResult<RecommendationResponse> {
        if (result is NetworkResult.Success && session != null && session == sessionKey()) {
            cacheManager.put(session, result.data)
        }
        return result
    }

    fun fetchAndCacheRecommendationAsync() = launchRecommendation { getRecommendation(useCache = false) }

    fun refreshAndCacheRecommendationAsync() = launchRecommendation { refreshRecommendation() }

    private fun launchRecommendation(fetch: suspend () -> NetworkResult<RecommendationResponse>) {
        scope.launch {
            val result = withTimeoutOrNull(30_000L) { fetch() }
            if (result == null || result is NetworkResult.Error) {
                Log.w("RecommendationRepository", "Background recommendation request did not succeed")
            }
        }
    }
}
