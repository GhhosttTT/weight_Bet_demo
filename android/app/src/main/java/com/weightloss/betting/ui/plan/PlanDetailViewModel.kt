package com.weightloss.betting.ui.plan

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.AcceptPlanRequest
import com.weightloss.betting.data.model.BettingPlan
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.repository.BettingPlanRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import javax.inject.Inject

sealed class PlanDetailState {
    object Loading : PlanDetailState()
    data class Success(val plan: BettingPlan) : PlanDetailState()
    data class Error(val message: String) : PlanDetailState()
}

sealed class AcceptPlanState {
    object Idle : AcceptPlanState()
    object Loading : AcceptPlanState()
    object Success : AcceptPlanState()
    data class Error(val message: String) : AcceptPlanState()
    data class PaymentRequired(val requiredAmount: Double, val message: String) : AcceptPlanState()
}

sealed class SharePlanState {
    object Idle : SharePlanState()
    object Loading : SharePlanState()
    data class Success(val shareUrl: String) : SharePlanState()
    data class Error(val message: String) : SharePlanState()
}

sealed class RevokeAchievementShareState {
    object Idle : RevokeAchievementShareState()
    object Loading : RevokeAchievementShareState()
    object Success : RevokeAchievementShareState()
    data class Error(val message: String) : RevokeAchievementShareState()
}

@HiltViewModel
class PlanDetailViewModel @Inject constructor(
    private val bettingPlanRepository: BettingPlanRepository,
    private val tokenManager: com.weightloss.betting.data.remote.TokenManager
) : ViewModel() {
    
    private val _planDetailState = MutableLiveData<PlanDetailState>()
    val planDetailState: LiveData<PlanDetailState> = _planDetailState
    
    private val _acceptPlanState = MutableLiveData<AcceptPlanState>(AcceptPlanState.Idle)
    val acceptPlanState: LiveData<AcceptPlanState> = _acceptPlanState
    
    private val decision = MutableLiveData<DecisionState>()
    val decisionState: LiveData<DecisionState> = decision
    private var loadedIdentity: com.weightloss.betting.data.remote.OnlineSessionIdentity? = null
    private var loadVersion = 0
    private val _sharePlanState = MutableLiveData<SharePlanState>(SharePlanState.Idle)
    val sharePlanState: LiveData<SharePlanState> = _sharePlanState
    private val _revokeAchievementShareState = MutableLiveData<RevokeAchievementShareState>(RevokeAchievementShareState.Idle)
    val revokeAchievementShareState: LiveData<RevokeAchievementShareState> = _revokeAchievementShareState
    
    fun getCurrentUserId(): String {
        return kotlinx.coroutines.runBlocking {
            tokenManager.getUserId() ?: ""
        }
    }
    
    fun loadPlanDetail(planId: String, forceRefresh: Boolean = false) {
        if (decision.value != null) return
        val version = ++loadVersion
        _planDetailState.value = PlanDetailState.Loading
        viewModelScope.launch {
            val identity = tokenManager.onlineSession()?.identity
            val result = bettingPlanRepository.getPlanDetails(planId, forceRefresh)
            if (version != loadVersion) return@launch
            if (identity == null || !tokenManager.isCurrent(identity)) {
                _planDetailState.value = PlanDetailState.Error("账号已变化，请重新打开计划")
                return@launch
            }
            if (result is NetworkResult.Success && result.data.id == planId) {
                loadedIdentity = identity
                _planDetailState.value = PlanDetailState.Success(result.data)
            } else {
                _planDetailState.value = PlanDetailState.Error("无法核对最新状态，请重新打开计划")
            }
        }
    }
    fun acceptPlan(
        planId: String,
        initialWeight: String,
        targetWeight: String
    ) {
        if (decision.value != null || _acceptPlanState.value is AcceptPlanState.Loading) return
        // Validate inputs
        val initialWeightDouble = initialWeight.toDoubleOrNull()
        if (initialWeightDouble == null || !initialWeightDouble.isFinite() || initialWeightDouble < 30 || initialWeightDouble > 300) {
            _acceptPlanState.value = AcceptPlanState.Error("初始体重必须在30-300kg之间")
            return
        }
        
        val targetWeightDouble = targetWeight.toDoubleOrNull()
        if (targetWeightDouble == null || !targetWeightDouble.isFinite() || targetWeightDouble < 30 || targetWeightDouble > 300) {
            _acceptPlanState.value = AcceptPlanState.Error("目标体重必须在30-300kg之间")
            return
        }
        
        if (targetWeightDouble >= initialWeightDouble) {
            _acceptPlanState.value = AcceptPlanState.Error("目标体重必须小于初始体重")
            return
        }
        
        val targetWeightLoss = initialWeightDouble - targetWeightDouble
        
        val request = AcceptPlanRequest(
            initialWeight = initialWeightDouble,
            targetWeight = targetWeightDouble
        )
        
        viewModelScope.launch {
            _acceptPlanState.value = AcceptPlanState.Loading
            
            when (val result = bettingPlanRepository.acceptPlan(planId, request)) {
                is NetworkResult.Success -> {
                    _acceptPlanState.value = AcceptPlanState.Success
                }
                is NetworkResult.Error -> {
                    // 检查是否是余额不足错误
                    when (val exception = result.exception) {
                        is com.weightloss.betting.data.remote.NetworkException.PaymentRequiredError -> {
                            _acceptPlanState.value = AcceptPlanState.PaymentRequired(
                                requiredAmount = exception.requiredAmount,
                                message = exception.message ?: "余额不足，需要充值"
                            )
                        }
                        else -> {
                            _acceptPlanState.value = AcceptPlanState.Error(
                                exception.message ?: "接受计划失败"
                            )
                        }
                    }
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }
    
    fun decide(planId: String, action: PlanDecision) {
        if (decision.value != null || _acceptPlanState.value is AcceptPlanState.Loading) return
        val plan = (_planDetailState.value as? PlanDetailState.Success)?.plan
        val identity = loadedIdentity
        decision.value = DecisionState.Loading
        viewModelScope.launch {
            val changed = DecisionState.Finished("账号或计划状态已变化，请重新打开计划。")
            if (identity == null || plan == null || plan.id != planId ||
                !action.allowed(plan, identity.owner) || !tokenManager.isCurrent(identity)) {
                decision.value = changed
                return@launch
            }
            val binding = com.weightloss.betting.data.model.PlanDecisionBinding(identity.owner, identity.generation)
            val result = when (action) {
                PlanDecision.EXIT, PlanDecision.DECLINE -> bettingPlanRepository.rejectPlan(planId, action.expected, binding)
                PlanDecision.CANCEL -> bettingPlanRepository.cancelPlan(planId, binding)
                PlanDecision.REVOKE -> bettingPlanRepository.revokePlan(planId, binding)
                PlanDecision.CONFIRM -> bettingPlanRepository.confirmPlan(planId, binding)
                PlanDecision.ABANDON -> bettingPlanRepository.abandonPlan(planId, true, binding)
            }
            if (!tokenManager.isCurrent(identity)) {
                decision.value = changed
                return@launch
            }
            val message = when (result) {
                is NetworkResult.Success -> action.success
                is NetworkResult.Error -> {
                    if (result.exception is com.weightloss.betting.data.remote.NetworkException.UnauthorizedError) {
                        decision.value = DecisionState.Finished("登录已失效，请重新登录后核对计划。")
                        return@launch
                    }
                    val progress = bettingPlanRepository.planProgress(planId, binding)
                    val receipt = if (progress is NetworkResult.Success)
                        progress.data.plans?.singleOrNull()?.takeIf { it.id == planId } else null
                    decisionFeedback(result.exception, receipt)
                }
                NetworkResult.Loading -> "结果待核对，请刷新计划列表。"
            }
            decision.value = if (tokenManager.isCurrent(identity)) DecisionState.Finished(message) else changed
        }
    }
    fun createResultShare(planId: String, displayMode: String = "metric") {
        viewModelScope.launch {
            _sharePlanState.value = SharePlanState.Loading
            when (val result = bettingPlanRepository.createResultShare(planId, displayMode)) {
                is NetworkResult.Success -> _sharePlanState.value = SharePlanState.Success(result.data.shareUrl)
                is NetworkResult.Error -> _sharePlanState.value = SharePlanState.Error(result.exception.message ?: "生成成果卡失败")
                is NetworkResult.Loading -> Unit
            }
        }
    }

    fun recordResultShareClick(token: String, anonymousId: String) {
        viewModelScope.launch { bettingPlanRepository.recordResultShareClick(token, anonymousId) }
    }

    fun revokeResultShare(planId: String) {
        viewModelScope.launch {
            _revokeAchievementShareState.value = RevokeAchievementShareState.Loading
            when (val result = bettingPlanRepository.revokeResultShare(planId)) {
                is NetworkResult.Success -> _revokeAchievementShareState.value = RevokeAchievementShareState.Success
                is NetworkResult.Error -> _revokeAchievementShareState.value = RevokeAchievementShareState.Error(
                    result.exception.message ?: "关闭成果分享失败"
                )
                is NetworkResult.Loading -> Unit
            }
        }
    }
}
