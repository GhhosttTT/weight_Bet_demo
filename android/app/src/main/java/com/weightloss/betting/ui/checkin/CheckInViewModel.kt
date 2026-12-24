package com.weightloss.betting.ui.checkin

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.CheckIn
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import com.weightloss.betting.data.repository.CheckInSubmission
import com.weightloss.betting.data.repository.BettingPlanRepository
import com.weightloss.betting.data.repository.CheckInData
import com.weightloss.betting.data.repository.CheckInRepository
import com.weightloss.betting.data.repository.RecommendationRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import javax.inject.Inject

sealed class CheckInState {
    object Idle : CheckInState()
    object Loading : CheckInState()
    data class Completed(val identity: OnlineSessionIdentity, val summary: CheckInSummary) : CheckInState()
    data class Error(val message: String) : CheckInState()
}

sealed class PhotoUploadState {
    object Idle : PhotoUploadState()
    object Loading : PhotoUploadState()
    data class Success(val photoUrl: String) : PhotoUploadState()
    data class Error(val message: String) : PhotoUploadState()
}

@HiltViewModel
class CheckInViewModel @Inject constructor(
    private val checkInRepository: CheckInRepository,
    private val recommendationRepository: RecommendationRepository,
    private val bettingPlanRepository: BettingPlanRepository,
    private val tokenManager: TokenManager
) : ViewModel() {

    private val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)

    private val _checkInState = MutableLiveData<CheckInState>(CheckInState.Idle)
    val checkInState: LiveData<CheckInState> = _checkInState

    private val _photoUploadState = MutableLiveData<PhotoUploadState>(PhotoUploadState.Idle)
    val photoUploadState: LiveData<PhotoUploadState> = _photoUploadState

    val offlineHistory = checkInRepository.observeMyOfflineHistory()
    suspend fun isCurrent(identity: OnlineSessionIdentity) = tokenManager.isCurrent(identity)

    fun createCheckIn(planId: String, weight: String, note: String?, photoPath: String? = null) =
        submit(listOf(planId), weight, note, photoPath)

    fun createCheckInForAllPlans(weight: String, note: String?, photoPath: String? = null) =
        submit(null, weight, note, photoPath)

    private fun submit(planIds: List<String>?, weight: String, note: String?, photoPath: String?) {
        val value = weight.toDoubleOrNull()
        if (value == null || !value.isFinite() || value < 30 || value > 300) {
            _checkInState.value = CheckInState.Error("体重必须在 30-300kg 之间"); return
        }
        if (_checkInState.value == CheckInState.Loading) return
        viewModelScope.launch {
            val identity = tokenManager.onlineSession()?.identity
            if (identity == null) { _checkInState.value = CheckInState.Error("请先登录"); return@launch }
            _checkInState.value = CheckInState.Loading
            val selected = planIds ?: when (val plans = bettingPlanRepository.getUserPlans(identity.owner, "active", forceRefresh = true)) {
                is NetworkResult.Success -> plans.data.map { it.id }
                else -> {
                    if (isCurrent(identity)) _checkInState.value = CheckInState.Error("获取计划列表失败")
                    return@launch
                }
            }
            if (!isCurrent(identity)) return@launch
            if (selected.isEmpty()) { _checkInState.value = CheckInState.Error("没有进行中的计划"); return@launch }
            val summary = CheckInSummary()
            var lastError = "打卡结果待确认，请查看历史"
            for (plan in selected) {
                if (!isCurrent(identity)) return@launch
                val result = checkInRepository.createCheckIn(CheckInData(identity.owner, plan, value, Date(), note=note), identity)
                if (!isCurrent(identity)) return@launch
                when (result) {
                    is NetworkResult.Success -> when (val saved = result.data) {
                        is CheckInSubmission.LocalSaved -> {
                            summary.local++
                            if (photoPath != null) summary.localPhoto++
                        }
                        is CheckInSubmission.ServerRecorded -> {
                            summary.server++
                            if (photoPath != null) {
                                if (!isCurrent(identity)) return@launch
                                val uploaded = checkInRepository.uploadPhoto(saved.checkIn.id, photoPath)
                                if (!isCurrent(identity)) return@launch
                                if (uploaded !is NetworkResult.Success) summary.photoFailed++
                            }
                        }
                    }
                    is NetworkResult.Error -> {
                        if (result.exception is NetworkException.CheckInUnconfirmedError) summary.unconfirmed++ else summary.failed++
                        lastError = result.exception.message ?: lastError
                    }
                    NetworkResult.Loading -> summary.unconfirmed++
                }
            }
            if (!isCurrent(identity)) return@launch
            if (summary.server + summary.local == 0) {
                _checkInState.value = CheckInState.Error(if (selected.size == 1) lastError else summary.message())
            } else {
                _checkInState.value = CheckInState.Completed(identity, summary)
                if (summary.server > 0 && isCurrent(identity)) recommendationRepository.refreshAndCacheRecommendationAsync()
            }
        }
    }
}

data class CheckInSummary(var server: Int = 0, var local: Int = 0, var unconfirmed: Int = 0,
    var photoFailed: Int = 0, var localPhoto: Int = 0, var failed: Int = 0) {
    fun message(): String {
        val lines = mutableListOf<String>()
        if (server > 0) lines += when {
            server == 1 && photoFailed == 1 -> "打卡已记录，照片未上传"
            server == 1 -> "打卡已记录"
            photoFailed > 0 -> "已记录 $server 个计划，$photoFailed 个照片未上传"
            else -> "已记录 $server 个计划"
        }
        if (local > 0) lines += if (local == 1) "体重本机已保存·待同步" else "$local 个计划本机已保存·待同步"
        if (localPhoto > 0) lines += "本机记录的照片未上传"
        if (failed > 0) lines += "$failed 个计划未记录"
        if (unconfirmed > 0) lines += "$unconfirmed 个计划结果待确认，请查看历史"
        return lines.joinToString("；")
    }
}
