package com.weightloss.betting.ui.profile

import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.weightloss.betting.data.model.User
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import com.weightloss.betting.data.repository.UserRepository
import com.weightloss.betting.data.repository.AuthRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import javax.inject.Inject

sealed class ProfileState {
    object Loading : ProfileState()
    data class Success(val user: User) : ProfileState()
    data class Error(val message: String) : ProfileState()
}

sealed class AccountDeletionState {
    object Idle : AccountDeletionState()
    object Loading : AccountDeletionState()
    data class Success(val identity: OnlineSessionIdentity) : AccountDeletionState()
    data class Error(val message: String) : AccountDeletionState()
}

@HiltViewModel
class ProfileViewModel @Inject constructor(
    private val userRepository: UserRepository,
    private val authRepository: AuthRepository
) : ViewModel() {
    
    private val _profileState = MutableLiveData<ProfileState>()
    val profileState: LiveData<ProfileState> = _profileState
    private val _accountDeletionState = MutableLiveData<AccountDeletionState>(AccountDeletionState.Idle)
    val accountDeletionState: LiveData<AccountDeletionState> = _accountDeletionState
    
    fun loadUserProfile(userId: String, forceRefresh: Boolean = false) {
        viewModelScope.launch {
            val started = authRepository.onlineSession() ?: return@launch
            if (started.identity.owner != userId) return@launch
            _profileState.value = ProfileState.Loading
            
            val result = userRepository.getUserProfile(userId, forceRefresh)
            if (!authRepository.isCurrent(started.identity)) return@launch
            when (result) {
                is NetworkResult.Success -> {
                    _profileState.value = ProfileState.Success(result.data)
                }
                is NetworkResult.Error -> {
                    _profileState.value = ProfileState.Error(
                        result.exception.message ?: "加载用户信息失败"
                    )
                }
                is NetworkResult.Loading -> {
                    // Already handled
                }
            }
        }
    }

    fun deleteAccount(userId: String) {
        viewModelScope.launch {
            val started = authRepository.onlineSession() ?: return@launch
            if (started.identity.owner != userId) return@launch
            _accountDeletionState.value = AccountDeletionState.Loading
            val result = userRepository.deleteUserAccount(userId)
            if (!authRepository.isCurrent(started.identity)) return@launch
            when (result) {
                is NetworkResult.Success -> _accountDeletionState.value = AccountDeletionState.Success(started.identity)
                is NetworkResult.Error -> _accountDeletionState.value = AccountDeletionState.Error(
                    result.exception.message ?: "账户删除失败"
                )
                is NetworkResult.Loading -> Unit
            }
        }
    }

    suspend fun logout(expected: OnlineSessionIdentity? = null): Boolean = authRepository.logout(expected)
}
