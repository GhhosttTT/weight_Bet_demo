package com.weightloss.betting.ui.settlement

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.SettlementSelectionStatus
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.NetworkException
import com.weightloss.betting.data.model.canSubmitChoice
import com.weightloss.betting.data.repository.SettlementRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import javax.inject.Inject

sealed class SettlementState {
    object Loading : SettlementState()
    data class Ready(val status: SettlementSelectionStatus, val roundChanged: Boolean = false) : SettlementState()
    data class Submitted(val status: SettlementSelectionStatus?, val refreshed: Boolean) : SettlementState()
    data class Error(val message: String) : SettlementState()
}

sealed class DisputeState {
    object Idle : DisputeState()
    object Submitting : DisputeState()
    data class Success(val dispute: com.weightloss.betting.data.model.DisputeResponse) : DisputeState()
    data class Error(val message: String) : DisputeState()
}

@HiltViewModel
class SettlementViewModel @Inject constructor(
    private val repository: SettlementRepository
) : ViewModel() {
    private val _state = MutableLiveData<SettlementState>()
    val state: LiveData<SettlementState> = _state
    private val _disputeState = MutableLiveData<DisputeState>(DisputeState.Idle)
    val disputeState: LiveData<DisputeState> = _disputeState

    private var statusGeneration = 0
    private var submittingChoice = false

    fun load(planId: String) {
        if (submittingChoice) return
        val generation = ++statusGeneration
        _state.value = SettlementState.Loading
        viewModelScope.launch {
            val result = repository.getStatus(planId)
            if (generation != statusGeneration) return@launch
            _state.value = readyStatus(result, planId, false)
        }
    }

    private fun readyStatus(result: NetworkResult<SettlementSelectionStatus>, planId: String, roundChanged: Boolean): SettlementState =
        when (result) {
            is NetworkResult.Success -> if (result.data.planId == planId && result.data.currentRound in 1..3) {
                SettlementState.Ready(result.data, roundChanged)
            } else SettlementState.Error("无法确认当前结算轮次，请返回重开")
            is NetworkResult.Error -> SettlementState.Error(result.exception.message ?: "加载结算状态失败")
            is NetworkResult.Loading -> SettlementState.Error("当前状态未确认，请返回重开")
        }

    fun submit(planId: String, selfAchieved: Boolean, opponentAchieved: Boolean, expectedRound: Int) {
        val status = (_state.value as? SettlementState.Ready)?.status ?: return
        if (submittingChoice || status.planId != planId || !status.canSubmitChoice ||
            expectedRound != status.currentRound) return
        submittingChoice = true
        ++statusGeneration
        _state.value = SettlementState.Loading
        viewModelScope.launch {
            try {
                when (val result = repository.submit(planId, selfAchieved, opponentAchieved, expectedRound)) {
                    is NetworkResult.Success -> {
                        if (result.data.planId != planId || result.data.round != expectedRound) {
                            _state.value = SettlementState.Error("回执轮次未确认，请返回重开")
                        } else {
                            val fresh = readyStatus(repository.getStatus(planId), planId, false)
                            _state.value = if (fresh is SettlementState.Ready) {
                                SettlementState.Submitted(fresh.status, true)
                            } else SettlementState.Submitted(null, false)
                        }
                    }
                    is NetworkResult.Error -> {
                        val error = result.exception
                        _state.value = if (error is NetworkException.ServerError && error.code == 409) {
                            readyStatus(repository.getStatus(planId), planId, true)
                        } else SettlementState.Error(error.message ?: "提交结算选择失败，请返回重开确认")
                    }
                    is NetworkResult.Loading -> _state.value = SettlementState.Error("提交状态未确认，请返回重开")
                }
            } finally {
                submittingChoice = false
            }
        }
    }

    fun submitDispute(settlementId: String, reason: String) {
        viewModelScope.launch {
            _disputeState.value = DisputeState.Submitting
            when (val result = repository.submitDispute(settlementId, reason)) {
                is NetworkResult.Success -> _disputeState.value = DisputeState.Success(result.data)
                is NetworkResult.Error -> _disputeState.value = DisputeState.Error(
                    result.exception.message ?: "提交争议失败"
                )
                is NetworkResult.Loading -> Unit
            }
        }
    }
}
