package com.weightloss.betting.ui.auth

import android.content.Intent
import android.view.Gravity
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import com.weightloss.betting.BuildConfig
import java.io.IOException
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
            if (BuildConfig.BUILD_TYPE == "preview") {
                validatePreviewSession()
                return@launch
            }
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
    
    // The temporary cloud instance resets both its database and token keys on restart.
    private suspend fun validatePreviewSession() {
        setContentView(TextView(this).apply {
            gravity = Gravity.CENTER
            textSize = 17f
            text = "正在连接双人内测服务…\n休眠后首次启动可能需要约一分钟"
        })
        val started = tokenManager.onlineSession()
        val signedIn = started != null
        val code = try {
            withTimeoutOrNull(125_000L) {
                if (signedIn) apiService.getPendingActions().code() else apiService.getLocale().code()
            }
        } catch (_: IOException) {
            null
        }
        if (started?.identity != tokenManager.onlineSession()?.identity) return
        when (code) {
            200 -> if (signedIn) navigateToMain() else navigateToLogin()
            401, 403 -> {
                if (started == null || tokenManager.clearIfCurrent(started)) navigateToLogin()
            }
            else -> AlertDialog.Builder(this)
                .setMessage("内测服务尚未连接，请稍后重试。")
                .setPositiveButton("重试") { _, _ -> checkLoginStatus() }
                .setNegativeButton("退出") { _, _ -> finish() }
                .setCancelable(false)
                .show()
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
