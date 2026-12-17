package com.weightloss.betting.data.repository

import com.weightloss.betting.data.local.CacheManager
import com.weightloss.betting.data.local.OfflineSyncService
import com.weightloss.betting.data.model.*
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import kotlinx.coroutines.flow.Flow
import com.weightloss.betting.data.remote.TokenManager
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File
import java.text.SimpleDateFormat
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
    private val tokenManager: TokenManager
) : BaseRepository() {
    
    private fun formatToString(date: Date): String {
        return SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(date)
    }
    
    /**
     * 创建打卡记录 (支持离线)
     */
    suspend fun createCheckIn(data: CheckInData): NetworkResult<CheckIn> {
        if (!offlineSyncService.isNetworkAvailable()) {
            if (data.userId.isBlank()) {
                return NetworkResult.Error(NetworkException.ValidationError("离线打卡需要用户 ID"))
            }
            val queued = offlineSyncService.addOfflineCheckIn(
                userId = data.userId,
                planId = data.planId,
                weight = data.weight,
                checkInDate = data.checkInDate,
                photoUrl = null,
                note = data.note
            )
            if (!queued) {
                return NetworkResult.Error(
                    NetworkException.ValidationError("当天已有一条本机打卡待补传，未重复保存")
                )
            }
            val localCheckIn = CheckIn(
                id = "offline-${UUID.randomUUID()}",
                userId = data.userId,
                planId = data.planId,
                weight = data.weight,
                checkInDate = data.checkInDate,
                photoUrl = null,
                note = data.note,
                reviewStatus = "pending",
                createdAt = Date()
            )
            cacheManager.cacheCheckIn(localCheckIn)
            return NetworkResult.Success(localCheckIn)
        }

        val request = CreateCheckInRequest(
            planId = data.planId,
            weight = data.weight,
            checkInDate = formatToString(data.checkInDate),
            note = data.note,
            userId = data.userId.takeIf { it.isNotBlank() }
        )
        
        return when (val result = safeApiCall { apiService.createCheckIn(request) }) {
            is NetworkResult.Success -> {
                // 缓存打卡记录
                cacheManager.cacheCheckIn(result.data)
                result
            }
            else -> result
        }
    }

    suspend fun uploadPhoto(checkInId: String, photoPath: String): NetworkResult<CheckIn> {
        val photoFile = File(photoPath)
        if (!photoFile.isFile) {
            return NetworkResult.Error(NetworkException.ValidationError("照片文件不存在"))
        }
        val requestBody = photoFile.asRequestBody("image/jpeg".toMediaType())
        val part = MultipartBody.Part.createFormData("photo", photoFile.name, requestBody)
        return safeApiCall { apiService.uploadCheckInPhoto(checkInId, part) }
    }
    
    /** 历史记录必须以服务器当前授权及审核状态为准。 */
    suspend fun getCheckInHistory(
        planId: String,
        userId: String? = null,
        forceRefresh: Boolean = false
    ): NetworkResult<List<CheckIn>> {
        val viewer = tokenManager.getUserId()
            ?: return NetworkResult.Error(NetworkException.UnauthorizedError("请重新登录"))
        val result = safeApiCall { apiService.getCheckInHistory(planId, userId ?: viewer) }
        return if (tokenManager.getUserId() == viewer) result
        else NetworkResult.Error(NetworkException.UnauthorizedError("登录状态已变更，请重试"))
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
    fun observeOfflineCheckIns(userId: String) = offlineSyncService.getOfflineCheckIns(userId)

    suspend fun syncOfflineCheckIns() = offlineSyncService.manualSync()
    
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
