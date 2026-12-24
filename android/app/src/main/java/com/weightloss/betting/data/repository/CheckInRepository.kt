package com.weightloss.betting.data.repository

import com.weightloss.betting.data.local.CacheManager
import com.weightloss.betting.data.local.OfflineSyncService
import com.weightloss.betting.data.local.checkInDayAt
import com.weightloss.betting.data.model.*
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import com.weightloss.betting.data.remote.exactCheckInReceipt
import com.google.gson.Gson
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.firstOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File
import java.util.*
import javax.inject.Inject
import javax.inject.Singleton

/**
 * 打卡 Repository - 处理打卡相关的数据操作
 * 集成本地缓存和离线支持
 */
@Singleton
class CheckInRepository @Inject constructor(
    private val apiService: ApiService,
    private val cacheManager: CacheManager,
    private val offlineSyncService: OfflineSyncService,
    private val tokenManager: TokenManager,
    private val gson: Gson
) : BaseRepository() {
    
    /**
     * 创建打卡记录 (支持离线)
     */
    suspend fun createCheckIn(data: CheckInData, expected: OnlineSessionIdentity): NetworkResult<CheckInSubmission> {
        if (expected.owner != data.userId || !tokenManager.isCurrent(expected))
            return NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
        val day = checkInDayAt(data.checkInDate)
        if (!offlineSyncService.isNetworkAvailable()) {
            val localId = offlineSyncService.addOfflineCheckIn(data.userId, data.planId, data.weight,
                data.checkInDate, day, null, data.note, expected)
                ?: return NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
            if (!tokenManager.isCurrent(expected)) return NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
            return NetworkResult.Success(CheckInSubmission.LocalSaved(localId, day))
        }
        val request = CreateCheckInRequest(data.planId, data.weight, day, data.note)
        var status = 0
        val result = safeApiCall { apiService.createCheckIn(request).also { status = it.code() } }
        if (!tokenManager.isCurrent(expected)) return NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
        val unknown = NetworkResult.Error(NetworkException.CheckInUnconfirmedError())
        return when (result) {
            is NetworkResult.Success -> {
                if (!exactCheckInReceipt(status, result.data, expected.owner, data.planId, day)) return unknown
                val requiredFields = listOf("created_at", "review_status")
                if (requiredFields.any { name -> result.data.get(name)?.let { it.isJsonPrimitive && it.asJsonPrimitive.isString && it.asString.isNotBlank() } != true })
                    return unknown
                if (result.data.get("weight")?.let { it.isJsonPrimitive && it.asJsonPrimitive.isNumber } != true) return unknown
                val confirmed = runCatching { gson.fromJson(result.data, CheckIn::class.java) }.getOrNull()
                    ?: return unknown
                if (confirmed.id.isBlank() || confirmed.userId != expected.owner || confirmed.planId != data.planId) return unknown
                if (!tokenManager.withCurrentSession(expected) { cacheManager.cacheCheckIn(confirmed) })
                    NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
                else NetworkResult.Success(CheckInSubmission.ServerRecorded(confirmed))
            }
            is NetworkResult.Error -> if (status == 0 || status in 200..299 || status >= 500)
                unknown else result
            NetworkResult.Loading -> unknown
        }
    }

    fun observeMyOfflineHistory() = offlineSyncService.observeHistory()

    suspend fun uploadPhoto(checkInId: String, photoPath: String): NetworkResult<CheckIn> {
        val photoFile = File(photoPath)
        if (!photoFile.isFile) {
            return NetworkResult.Error(NetworkException.ValidationError("照片文件不存在"))
        }
        val requestBody = photoFile.asRequestBody("image/jpeg".toMediaType())
        val part = MultipartBody.Part.createFormData("photo", photoFile.name, requestBody)
        return safeApiCall { apiService.uploadCheckInPhoto(checkInId, part) }
    }
    
    /**
     * 获取打卡历史 (优先从缓存读取)
     */
    suspend fun getCheckInHistory(
        planId: String,
        userId: String? = null,
        forceRefresh: Boolean = false,
        expected: OnlineSessionIdentity? = null
    ): NetworkResult<List<CheckIn>> {
        if (expected != null && (userId != expected.owner || !tokenManager.isCurrent(expected))) return NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
        // 如果不强制刷新,先尝试从缓存读取
        if (!forceRefresh) {
            val cachedCheckIns = if (userId != null) {
                cacheManager.getCachedUserCheckIns(planId, userId).firstOrNull()
            } else {
                cacheManager.getCachedCheckIns(planId).firstOrNull()
            }
            
            if (cachedCheckIns != null && cachedCheckIns.isNotEmpty()) {
                return NetworkResult.Success(cachedCheckIns)
            }
        }
        
        // 从网络获取
        val requestedUserId = userId ?: return NetworkResult.Error(
            NetworkException.ValidationError("获取打卡历史需要用户 ID")
        )
        return when (val result = safeApiCall { apiService.getCheckInHistory(planId, requestedUserId) }) {
            is NetworkResult.Success -> {
                if (expected != null) {
                    val records = result.data.filter { it.userId == expected.owner && it.planId == planId }
                    if (!tokenManager.withCurrentSession(expected) { cacheManager.cacheCheckIns(records) })
                        NetworkResult.Error(NetworkException.UnauthorizedError("登录会话已变更"))
                    else NetworkResult.Success(records)
                } else {
                    cacheManager.cacheCheckIns(result.data)
                    result
                }
            }
            else -> result
        }
    }
    
    /**
     * 观察缓存的打卡历史
     */
    fun observeCachedCheckIns(planId: String, userId: String? = null): Flow<List<CheckIn>> {
        return if (userId != null) {
            cacheManager.getCachedUserCheckIns(planId, userId)
        } else {
            cacheManager.getCachedCheckIns(planId)
        }
    }
    
    /**
     * 获取进度统计
     */
    suspend fun getProgress(
        planId: String,
        userId: String
    ): NetworkResult<ProgressStats> {
        return safeApiCall { apiService.getProgress(planId) }
    }
    
    fun observePendingSyncCount(): Flow<Int> {
        return offlineSyncService.observePendingCount()
    }
    
    /**
     * 手动触发同步
     */
    suspend fun syncOfflineCheckIns() {
        offlineSyncService.manualSync()
    }
    
    /**
     * 清除打卡缓存
     */
    suspend fun clearCache(planId: String? = null) {
        if (planId != null) {
            cacheManager.clearCheckInCacheByPlan(planId)
        } else {
            cacheManager.clearCheckInCache()
        }
    }
}

/**
 * 打卡数据 (用于创建打卡)
 */
data class CheckInData(
    val userId: String,
    val planId: String,
    val weight: Double,
    val checkInDate: java.util.Date,
    val photoUrl: String? = null,
    val note: String? = null
)


sealed class CheckInSubmission {
    data class ServerRecorded(val checkIn: CheckIn) : CheckInSubmission()
    data class LocalSaved(val localId: Long, val day: String) : CheckInSubmission()
}
