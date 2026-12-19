package com.weightloss.betting.ui.auth

import android.content.Intent
import android.os.Bundle
import androidx.lifecycle.lifecycleScope
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.util.LanguageManager
import com.weightloss.betting.ui.MainActivity
import com.weightloss.betting.ui.base.BaseActivity
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import javax.inject.Inject

/**
 * 启动页 - 检查用户登录状态
 */
@AndroidEntryPoint
class SplashActivity : BaseActivity() {
    
    @Inject
    lateinit var tokenManager: TokenManager

    @Inject
    lateinit var apiService: ApiService
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        
        // 检查登录状态
        checkLoginStatus()
    }
    
    private fun checkLoginStatus() {
        lifecycleScope.launch {
            if (!LanguageManager.hasUserOverride(this@SplashActivity)) {
                withTimeoutOrNull(2000) { runCatching { apiService.getLocale() }.getOrNull() }
                    ?.body()?.language?.let {
                    LanguageManager.applyServerLanguage(this@SplashActivity, it)
                }
            }
            val accessToken = tokenManager.getAccessToken()
            
            if (accessToken != null) {
                // 已登录,跳转到主页
                navigateToMain()
            } else {
                // 未登录,跳转到登录页
                navigateToLogin()
            }
        }
    }
    
    private fun navigateToMain() {
        val intent = Intent(this, MainActivity::class.java)
        startActivity(intent)
        finish()
    }
    
    private fun navigateToLogin() {
        val intent = Intent(this, LoginActivity::class.java)
        startActivity(intent)
        finish()
    }
}
