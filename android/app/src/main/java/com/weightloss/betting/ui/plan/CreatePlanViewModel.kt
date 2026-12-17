package com.weightloss.betting.ui.plan

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.BettingPlan
import com.weightloss.betting.data.model.CreatePlanRequest
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.repository.BettingPlanRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.*
import javax.inject.Inject

sealed class CreatePlanState {
    object Idle : CreatePlanState()
    object Loading : CreatePlanState()
    object OutcomeUnknown : CreatePlanState()
    data class Success(val plan: BettingPlan) : CreatePlanState()
    data class Error(val message: String) : CreatePlanState()
    data class PaymentRequired(val requiredAmount: Double, val message: String) : CreatePlanState()
}

@HiltViewModel
class CreatePlanViewModel @Inject constructor(
    private val bettingPlanRepository: BettingPlanRepository
) : ViewModel() {
    
    // MaterialDatePicker supplies the selected civil dates as UTC midnight.
    // Explicitly preserve those days and send a datetime to the server.
    private val apiDateFormat = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply {
        timeZone = TimeZone.getTimeZone("UTC")
    }

    private val _createPlanState = MutableLiveData<CreatePlanState>(CreatePlanState.Idle)
    val createPlanState: LiveData<CreatePlanState> = _createPlanState
    
    fun isCreationLocked(): Boolean = when (_createPlanState.value) {
        CreatePlanState.Loading, CreatePlanState.OutcomeUnknown, is CreatePlanState.Success -> true
        else -> false
    }

    fun validateDraft(
        betAmount: String,
        startDate: Date?,
        endDate: Date?,
        initialWeight: String,
        targetWeight: String
    ): String? {
        val amount = betAmount.toDoubleOrNull()
        if (amount == null || !amount.isFinite() || amount < 0.01) return "赌金不能少于0.01元"
        if (startDate == null || endDate == null) return "请选择计划日期范围"
        if (!endDate.after(startDate)) return "结束日期必须晚于开始日期"
        if ((endDate.time - startDate.time) / 86_400_000L > 365) return "计划时长不能超过365天"
        val initial = initialWeight.toDoubleOrNull()
        if (initial == null || !initial.isFinite() || initial !in 30.0..300.0) return "初始体重必须在30-300kg之间"
        val target = targetWeight.toDoubleOrNull()
        if (target == null || !target.isFinite() || target !in 30.0..300.0) return "目标体重必须在30-300kg之间"
        if (target >= initial) return "目标体重必须小于初始体重"
        return null
    }

    fun createPlan(
        betAmount: String,
        startDate: Date,
        endDate: Date,
        initialWeight: String,
        targetWeight: String,
        description: String?,
        inviteeId: String? = null
    ) {
        if (isCreationLocked()) return
        validateDraft(betAmount, startDate, endDate, initialWeight, targetWeight)?.let {
            _createPlanState.value = CreatePlanState.Error(it)
            return
        }

        val request = CreatePlanRequest(
            betAmount = betAmount.toDouble(),
            startDate = apiDateFormat.format(startDate),
            endDate = apiDateFormat.format(endDate),
            initialWeight = initialWeight.toDouble(),
            targetWeight = targetWeight.toDouble(),
            description = description,
            inviteeId = inviteeId
        )
        
        _createPlanState.value = CreatePlanState.Loading
        viewModelScope.launch {
            
            when (val result = bettingPlanRepository.createPlan(request)) {
                is NetworkResult.Success -> {
                    _createPlanState.value = CreatePlanState.Success(result.data)
                }
                is NetworkResult.Error -> {
                    // 检查是否是余额不足错误
                    when (val exception = result.exception) {
                        is NetworkException.PaymentRequiredError -> {
                            _createPlanState.value = CreatePlanState.PaymentRequired(
                                requiredAmount = exception.requiredAmount,
                                message = exception.message ?: "余额不足，需要充值"
                            )
                        }
                        else -> {
                            val uncertain = exception is NetworkException.TimeoutError ||
                                exception is NetworkException.NetworkError ||
                                (exception is NetworkException.ServerError && exception.code >= 500)
                            _createPlanState.value = if (uncertain) {
                                CreatePlanState.OutcomeUnknown
                            } else {
                                CreatePlanState.Error(exception.message ?: "创建计划失败")
                            }
                        }
                    }
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }
}
