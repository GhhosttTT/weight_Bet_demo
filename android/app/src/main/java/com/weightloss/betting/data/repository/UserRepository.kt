package com.weightloss.betting.data.repository

import com.weightloss.betting.data.local.CacheManager
import com.weightloss.betting.data.model.*
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.remote.TokenManager
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.firstOrNull
import javax.inject.Inject
import javax.inject.Singleton

/**
 * 用户 Repository - 处理用户信息相关的数据操作
 * 集成本地缓存策略
 */
@Singleton
class UserRepository @Inject constructor(
    private val apiService: ApiService,
    private val cacheManager: CacheManager,
    private val tokenManager: TokenManager
) : BaseRepository() {
    
    /**
     * 获取用户信息 (优先从缓存读取)
     */
    suspend fun getUserProfile(userId: String, forceRefresh: Boolean = false): NetworkResult<User> {
        val started = tokenManager.onlineSession()
        if (started == null || started.identity.owner != userId)
            return NetworkResult.Error(NetworkException.UnauthorizedError("当前用户身份未确认"))
        if (!forceRefresh) {
            val cached = cacheManager.getCachedUser(userId).firstOrNull()
            if (!tokenManager.isCurrent(started.identity))
                return NetworkResult.Error(NetworkException.NetworkError("登录会话已变更"))
            if (cached != null && cached.id == userId) return NetworkResult.Success(cached)
        }
        val result = safeApiCall { apiService.getUserProfile(userId) }
        if (!tokenManager.isCurrent(started.identity))
            return NetworkResult.Error(NetworkException.NetworkError("登录会话已变更"))
        if (result is NetworkResult.Success) {
            if (result.data.id != userId) return NetworkResult.Error(NetworkException.NetworkError("用户回执不匹配"))
            if (!tokenManager.withCurrentSession(started.identity) { cacheManager.cacheUser(result.data) })
                return NetworkResult.Error(NetworkException.NetworkError("登录会话已变更"))
            if (!tokenManager.isCurrent(started.identity))
                return NetworkResult.Error(NetworkException.NetworkError("登录会话已变更"))
        }
        return result
    }

    /**
     * 观察缓存的用户信息
     */
    fun observeCachedUser(userId: String): Flow<User?> {
        return cacheManager.getCachedUser(userId)
    }
    
    /**
     * 更新用户信息
     */
    suspend fun updateUserProfile(
        userId: String,
        request: UpdateUserRequest
    ): NetworkResult<User> {
        return when (val result = safeApiCall { apiService.updateUserProfile(userId, request) }) {
            is NetworkResult.Success -> {
                // 更新缓存
                cacheManager.cacheUser(result.data)
                result
            }
            else -> result
        }
    }

    suspend fun deleteUserAccount(userId: String): NetworkResult<Map<String, String>> {
        return safeApiCall { apiService.deleteUserAccount(userId) }
    }

    suspend fun bindPaymentMethod(userId: String, paymentMethodId: String): NetworkResult<User> {
        return when (val result = safeApiCall {
            apiService.bindPaymentMethod(userId, BindPaymentMethodRequest(paymentMethodId))
        }) {
            is NetworkResult.Success -> {
                cacheManager.cacheUser(result.data)
                result
            }
            else -> result
        }
    }
    
    /**
     * 获取账户余额
     */
    suspend fun getBalance(userId: String): NetworkResult<Balance> {
        return safeApiCall { apiService.getBalance(userId) }
    }
    
    /**
     * 获取交易历史
     */
    suspend fun getTransactions(
        userId: String,
        page: Int = 1,
        limit: Int = 50
    ): NetworkResult<List<Transaction>> {
        val offset = (page - 1).coerceAtLeast(0) * limit
        return safeApiCall { apiService.getTransactions(userId, offset, limit) }
    }
    
    /**
     * 清除用户缓存
     */
    suspend fun clearCache() {
        cacheManager.clearUserCache()
    }
}
