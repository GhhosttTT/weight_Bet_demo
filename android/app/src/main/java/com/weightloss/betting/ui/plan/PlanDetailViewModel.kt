package com.weightloss.betting.ui.plan

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.AcceptPlanRequest
import com.weightloss.betting.data.model.BettingPlan
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import com.weightloss.betting.data.repository.BettingPlanRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import javax.inject.Inject

sealed class PlanDetailState {
    object Loading : PlanDetailState()
    data class Success(val plan: BettingPlan) : PlanDetailState()
    data class Error(
        val message: String,
        val canRetry: Boolean,
        val missingOrForbidden: Boolean = false
    ) : PlanDetailState()
}

sealed class AcceptPlanState {
    object Idle : AcceptPlanState()
    object Loading : AcceptPlanState()
    data class Rejected(val asInvitee: Boolean) : AcceptPlanState()
    object InvitationUnavailable : AcceptPlanState()
    data class VerifyAcceptance(val actorId: String, val uncertain: Boolean) : AcceptPlanState()
    data class Error(val message: String) : AcceptPlanState()
    data class PaymentRequired(val requiredAmount: Double, val message: String) : AcceptPlanState()
}

sealed class RevokePlanState {
    object Idle : RevokePlanState()
    object Loading : RevokePlanState()
    object Success : RevokePlanState()
    data class Error(val message: String) : RevokePlanState()
}

sealed class ConfirmPlanState {
    object Idle : ConfirmPlanState()
    object Loading : ConfirmPlanState()
    object Success : ConfirmPlanState()
    data class Error(val message: String) : ConfirmPlanState()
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
    private val authRepository: com.weightloss.betting.data.repository.AuthRepository,
    private val tokenManager: com.weightloss.betting.data.remote.TokenManager
) : ViewModel() {
    
    private val _planDetailState = MutableLiveData<PlanDetailState>()
    val planDetailState: LiveData<PlanDetailState> = _planDetailState
    
    private val _acceptPlanState = MutableLiveData<AcceptPlanState>(AcceptPlanState.Idle)
    val acceptPlanState: LiveData<AcceptPlanState> = _acceptPlanState
    
    private val _revokePlanState = MutableLiveData<RevokePlanState>(RevokePlanState.Idle)
    val revokePlanState: LiveData<RevokePlanState> = _revokePlanState
    
    private val _confirmPlanState = MutableLiveData<ConfirmPlanState>(ConfirmPlanState.Idle)
    val confirmPlanState: LiveData<ConfirmPlanState> = _confirmPlanState
    private val _sharePlanState = MutableLiveData<SharePlanState>(SharePlanState.Idle)
    val sharePlanState: LiveData<SharePlanState> = _sharePlanState
    private val _revokeAchievementShareState = MutableLiveData<RevokeAchievementShareState>(RevokeAchievementShareState.Idle)
    val revokeAchievementShareState: LiveData<RevokeAchievementShareState> = _revokeAchievementShareState
    
    private val _canOpenSettlement = MutableLiveData(false)
    val canOpenSettlement: LiveData<Boolean> = _canOpenSettlement
    private var settlementAvailabilityJob: kotlinx.coroutines.Job? = null

    fun refreshSettlementAvailability(planId: String) {
        settlementAvailabilityJob?.cancel()
        settlementAvailabilityJob = viewModelScope.launch {
            val userId = tokenManager.getUserId() ?: return@launch
            val result = authRepository.getPendingActions()
            _canOpenSettlement.value = tokenManager.getUserId() == userId &&
                result is NetworkResult.Success &&
                result.data.settlements.any { it.planId == planId }
        }
    }

    fun getCurrentUserId(): String {
        return kotlinx.coroutines.runBlocking {
            tokenManager.getUserId() ?: ""
        }
    }
    
    private var planDetailJob: Job? = null
    private var cancellationSubmitting = false
    private var cancellationActorId: String? = null

    fun isCheckingCancellation(): Boolean = cancellationSubmitting || cancellationActorId != null

    fun cancelUnstartedPlan(planId: String) {
        if (isCheckingCancellation() || _confirmPlanState.value is ConfirmPlanState.Loading) return
        val plan = (_planDetailState.value as? PlanDetailState.Success)?.plan ?: return
        if (plan.id != planId || plan.status != "waiting_double_check") return
        cancellationSubmitting = true
        planDetailJob?.cancel()
        _planDetailState.value = PlanDetailState.Loading
        viewModelScope.launch {
            val actorId = tokenManager.getUserId()
            if (actorId.isNullOrBlank() || actorId != plan.creatorId) {
                cancellationSubmitting = false
                _planDetailState.value = PlanDetailState.Error("当前账号无权取消这个计划，请返回。", false)
                return@launch
            }
            val result = bettingPlanRepository.cancelPlan(planId)
            ensureActive()
            cancellationSubmitting = false
            if (tokenManager.getUserId() != actorId) {
                _planDetailState.value = PlanDetailState.Error("登录状态已变更，请返回后重新登录。", false)
                return@launch
            }
            cancellationActorId = actorId
            val httpError = (result as? NetworkResult.Error)?.exception as? NetworkException.ServerError
            if (result is NetworkResult.Success || httpError?.code in setOf(400, 403, 404, 409)) {
                verifyCancellation(planId)
            } else {
                _planDetailState.value = PlanDetailState.Error(
                    "未能确认计划是否已取消。请先查询最新状态，不要重复提交。",
                    true
                )
            }
        }
    }

    /** A cancellation check is read-only and never replays the previous request. */
    fun verifyCancellation(planId: String) {
        val actorId = cancellationActorId ?: return
        planDetailJob?.cancel()
        planDetailJob = viewModelScope.launch {
            _planDetailState.value = PlanDetailState.Loading
            val result = bettingPlanRepository.getPlanDetails(planId, forceRefresh = true)
            ensureActive()
            if (tokenManager.getUserId() != actorId) {
                _planDetailState.value = PlanDetailState.Error("登录状态已变更，请返回后重新登录。", false)
                return@launch
            }
            when (result) {
                is NetworkResult.Success -> {
                    val plan = result.data
                    if (plan.id != planId || plan.creatorId != actorId) {
                        _planDetailState.value = PlanDetailState.Error("当前账号无权查看这个计划，请返回。", false)
                    } else if (plan.status in setOf("waiting_double_check", "pending")) {
                        _planDetailState.value = PlanDetailState.Error(
                            "最新状态显示计划仍未取消。可稍后再查，或返回计划列表。",
                            true
                        )
                    } else {
                        cancellationActorId = null
                        _planDetailState.value = PlanDetailState.Success(plan)
                    }
                }
                is NetworkResult.Error -> {
                    val error = result.exception
                    _planDetailState.value = if (error is NetworkException.UnauthorizedError ||
                        (error is NetworkException.ServerError && error.code in setOf(403, 404))
                    ) {
                        PlanDetailState.Error("找不到这个计划，或当前账号没有查看权限。请返回。", false)
                    } else {
                        PlanDetailState.Error("暂时查不到最新状态，请检查网络后再查，或返回。", true)
                    }
                }
                is NetworkResult.Loading -> Unit
            }
        }
    }

    fun loadPlanDetail(planId: String, forceRefresh: Boolean = false) {
        if (_acceptPlanState.value is AcceptPlanState.VerifyAcceptance || isCheckingCancellation()) return
        planDetailJob?.cancel()
        planDetailJob = viewModelScope.launch {
            _planDetailState.value = PlanDetailState.Loading
            val userId = tokenManager.getUserId()
            if (userId.isNullOrBlank()) {
                _planDetailState.value = PlanDetailState.Error("登录已失效，请返回后重新登录。", false)
                return@launch
            }
            val result = bettingPlanRepository.getPlanDetails(planId, forceRefresh)
            ensureActive()
            if (tokenManager.getUserId() != userId) {
                _planDetailState.value = PlanDetailState.Error("登录状态已变更，请返回后重新登录。", false)
                return@launch
            }
            ensureActive()
            when (result) {
                is NetworkResult.Success -> _planDetailState.value = PlanDetailState.Success(result.data)
                is NetworkResult.Error -> {
                    val failure = result.exception
                    _planDetailState.value = when {
                        failure is NetworkException.UnauthorizedError ->
                            PlanDetailState.Error("登录已失效，请返回后重新登录。", false)
                        failure is NetworkException.ServerError && failure.code in listOf(403, 404) ->
                            PlanDetailState.Error("找不到这个计划，或当前账号没有查看权限。", false, missingOrForbidden = true)
                        else -> PlanDetailState.Error("计划详情暂时加载失败，请检查网络后重试。", true)
                    }
                }
                is NetworkResult.Loading -> Unit
            }
        }
    }
    
    fun showInvitationUnavailable() {
        planDetailJob?.cancel()
        _planDetailState.value = PlanDetailState.Error(
            "这个邀请已撤回、过期或已处理，无法打开。请返回。",
            false
        )
    }

    private fun isMissingInvitation(error: NetworkException): Boolean =
        error is NetworkException.ServerError && error.code in setOf(403, 404, 409, 410)

    private suspend fun checkInvitationBeforeResponding(planId: String): Boolean {
        return when (val current = bettingPlanRepository.getPlanDetails(planId, forceRefresh = true)) {
            is NetworkResult.Success -> {
                val plan = current.data
                if (plan.status == "pending" && plan.participantId == null) {
                    true
                } else {
                    _acceptPlanState.value = AcceptPlanState.InvitationUnavailable
                    false
                }
            }
            is NetworkResult.Error -> {
                // Withdraw access to old details when the server says the invitation no longer exists.
                _acceptPlanState.value = if (isMissingInvitation(current.exception)) {
                    AcceptPlanState.InvitationUnavailable
                } else {
                    AcceptPlanState.Error("暂时无法核实邀请，请检查网络后重试。")
                }
                false
            }
            is NetworkResult.Loading -> false
        }
    }

    private fun acceptanceNeedsVerification(verification: AcceptPlanState.VerifyAcceptance, message: String) {
        _acceptPlanState.value = verification
        _planDetailState.value = PlanDetailState.Error(message, canRetry = true)
    }

    /** A check after a submitted response reads server state; it never resends the old form. */
    fun verifyAcceptance(planId: String) {
        val verification = _acceptPlanState.value as? AcceptPlanState.VerifyAcceptance ?: return
        planDetailJob?.cancel()
        planDetailJob = viewModelScope.launch {
            _planDetailState.value = PlanDetailState.Loading
            val result = bettingPlanRepository.getPlanDetails(planId, forceRefresh = true)
            ensureActive()
            if (tokenManager.getUserId() != verification.actorId) {
                _planDetailState.value = PlanDetailState.Error("登录状态已变更，请返回后重新登录。", false)
                return@launch
            }
            when (result) {
                is NetworkResult.Success -> {
                    val plan = result.data
                    if (plan.id == planId && plan.participantId == verification.actorId && plan.status != "pending") {
                        _acceptPlanState.value = AcceptPlanState.Idle
                        _planDetailState.value = PlanDetailState.Success(plan)
                    } else if (plan.id == planId && plan.status == "pending" && plan.participantId == null) {
                        acceptanceNeedsVerification(
                            verification,
                            if (verification.uncertain) {
                                "暂未查到参与结果。请稍后再查，或返回邀请列表；不要重复提交。"
                            } else {
                                "没有接受这项邀请。请返回列表查看，或重新查询最新状态。"
                            }
                        )
                    } else {
                        _acceptPlanState.value = AcceptPlanState.InvitationUnavailable
                    }
                }
                is NetworkResult.Error -> {
                    if (isMissingInvitation(result.exception)) {
                        _acceptPlanState.value = AcceptPlanState.InvitationUnavailable
                    } else {
                        acceptanceNeedsVerification(verification, "暂时查不到最新状态，请检查网络后再查，或返回。")
                    }
                }
                is NetworkResult.Loading -> Unit
            }
        }
    }

    fun acceptPlan(
        planId: String,
        initialWeight: String,
        targetWeight: String
    ) {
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
        
        val request = AcceptPlanRequest(
            initialWeight = initialWeightDouble,
            targetWeight = targetWeightDouble
        )
        
        if (_acceptPlanState.value is AcceptPlanState.VerifyAcceptance ||
            _acceptPlanState.value in setOf(AcceptPlanState.Loading, AcceptPlanState.InvitationUnavailable)
        ) return
        _acceptPlanState.value = AcceptPlanState.Loading
        viewModelScope.launch {
            val actorId = tokenManager.getUserId()
            if (actorId.isNullOrBlank()) {
                _acceptPlanState.value = AcceptPlanState.Error("登录已失效，请重新登录。")
                return@launch
            }
            if (!checkInvitationBeforeResponding(planId)) return@launch
            if (tokenManager.getUserId() != actorId) return@launch
            val result = bettingPlanRepository.acceptPlan(planId, request)
            ensureActive()
            if (tokenManager.getUserId() != actorId) {
                _planDetailState.value = PlanDetailState.Error("登录状态已变更，请返回后重新登录。", false)
                return@launch
            }
            when (result) {
                is NetworkResult.Success -> {
                    val plan = result.data
                    val review = AcceptPlanState.VerifyAcceptance(actorId, uncertain = true)
                    acceptanceNeedsVerification(review, "尚未核实参与结果。请查询最新状态，不要重复提交。")
                    if (plan.id == planId && plan.participantId == actorId && plan.status != "pending") {
                        // The write response can omit names and other detail fields; render the fresh result.
                        verifyAcceptance(planId)
                    }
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
                            val definitiveRejection = exception is NetworkException.ServerError &&
                                exception.code in setOf(400, 403, 404, 409, 410, 422)
                            val review = AcceptPlanState.VerifyAcceptance(actorId, uncertain = !definitiveRejection)
                            acceptanceNeedsVerification(
                                review,
                                if (definitiveRejection) {
                                    "这次提交未被接受，请查询最新状态。"
                                } else {
                                    "未能确认是否已接受，请先查询最新状态，不要重复提交。"
                                }
                            )
                            if (definitiveRejection) verifyAcceptance(planId)
                        }
                    }
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }
    
    fun rejectPlan(planId: String, asInvitee: Boolean = false) {
        if (_acceptPlanState.value in setOf(AcceptPlanState.Loading, AcceptPlanState.InvitationUnavailable)) return
        _acceptPlanState.value = AcceptPlanState.Loading
        viewModelScope.launch {
            if (asInvitee && !checkInvitationBeforeResponding(planId)) return@launch
            
            when (val result = bettingPlanRepository.rejectPlan(planId)) {
                is NetworkResult.Success -> {
                    _acceptPlanState.value = AcceptPlanState.Rejected(asInvitee)
                }
                is NetworkResult.Error -> {
                    if (!asInvitee || checkInvitationBeforeResponding(planId)) {
                        _acceptPlanState.value = AcceptPlanState.Error(
                            result.exception.message ?: "拒绝计划失败"
                        )
                    }
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }
    
    fun revokePlan(planId: String) {
        viewModelScope.launch {
            _revokePlanState.value = RevokePlanState.Loading
            
            when (val result = bettingPlanRepository.revokePlan(planId)) {
                is NetworkResult.Success -> {
                    _revokePlanState.value = RevokePlanState.Success
                }
                is NetworkResult.Error -> {
                    _revokePlanState.value = RevokePlanState.Error(
                        result.exception.message ?: "撤销计划失败"
                    )
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }
    
    fun confirmPlan(planId: String) {
        if (isCheckingCancellation()) return
        viewModelScope.launch {
            _confirmPlanState.value = ConfirmPlanState.Loading
            
            when (val result = bettingPlanRepository.confirmPlan(planId)) {
                is NetworkResult.Success -> {
                    _confirmPlanState.value = ConfirmPlanState.Success
                }
                is NetworkResult.Error -> {
                    _confirmPlanState.value = ConfirmPlanState.Error(
                        result.exception.message ?: "确认计划失败"
                    )
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }

    fun consumeResultShare() {
        _sharePlanState.value = SharePlanState.Idle
    }

    fun createResultShare(planId: String, displayMode: String) {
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
