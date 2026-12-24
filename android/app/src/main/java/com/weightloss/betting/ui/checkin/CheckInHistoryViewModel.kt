package com.weightloss.betting.ui.checkin

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.CheckIn
import com.weightloss.betting.data.local.OfflineHistoryRow
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import com.weightloss.betting.data.repository.CheckInRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collect
import javax.inject.Inject

data class CheckInHistoryScreen(
    val identity: OnlineSessionIdentity? = null,
    val local: List<OfflineHistoryRow> = emptyList(),
    val server: List<CheckIn> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null
)

@HiltViewModel
class CheckInHistoryViewModel @Inject constructor(
    private val repository: CheckInRepository,
    private val tokenManager: TokenManager
) : ViewModel() {
    private val _state = MutableLiveData(CheckInHistoryScreen())
    val state: LiveData<CheckInHistoryScreen> = _state
    private var plan: String? = null
    private var localOnly = false
    private var watch: Job? = null
    private var request: Job? = null
    private var serial = 0L
    suspend fun isCurrent(identity: OnlineSessionIdentity?) = identity != null && tokenManager.isCurrent(identity)

    fun open(planId: String?, onlyLocal: Boolean) {
        watch?.cancel(); request?.cancel(); serial++
        plan = planId; localOnly = onlyLocal
        _state.value = CheckInHistoryScreen()
        watch = viewModelScope.launch {
            var initialized = false
            repository.observeMyOfflineHistory().collect { snapshot ->
                val identity = snapshot.identity?.takeIf { tokenManager.isCurrent(it) }
                val prior = _state.value ?: CheckInHistoryScreen()
                val local = if (identity == null) emptyList() else snapshot.rows.filter { onlyLocal || it.planId == planId }
                if (identity != prior.identity || !initialized) {
                    request?.cancel(); serial++
                    _state.value = CheckInHistoryScreen(identity, local)
                    if (!initialized && identity != null && !onlyLocal) reload()
                    initialized = true
                } else {
                    _state.value = prior.copy(local = local)
                }
            }
        }
    }

    fun reload() {
        if (localOnly) return
        val currentPlan = plan ?: return
        val identity = _state.value?.identity ?: return
        request?.cancel()
        val version = ++serial
        request = viewModelScope.launch {
            if (!isCurrent(identity)) return@launch
            _state.value = (_state.value ?: CheckInHistoryScreen()).copy(loading = true, error = null)
            val result = repository.getCheckInHistory(currentPlan, identity.owner, forceRefresh = true, expected = identity)
            if (serial != version || plan != currentPlan || !isCurrent(identity) || _state.value?.identity != identity) return@launch
            val prior = _state.value ?: return@launch
            _state.value = when (result) {
                is NetworkResult.Success -> prior.copy(server = result.data.filter { it.userId == identity.owner && it.planId == currentPlan }, loading = false, error = null)
                is NetworkResult.Error -> prior.copy(loading = false, error = result.exception.message ?: "服务器历史暂不可用")
                NetworkResult.Loading -> prior.copy(loading = false, error = "服务器历史暂不可用")
            }
        }
    }
}
