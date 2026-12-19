package com.weightloss.betting

import android.app.Application
import com.stripe.android.PaymentConfiguration
import com.xuexiang.xui.XUI
import com.weightloss.betting.util.LanguageManager
import dagger.hilt.android.HiltAndroidApp

/**
 * Application 类 - Hilt 依赖注入入口
 */
@HiltAndroidApp
class WeightLossBettingApp : Application() {
    
    override fun onCreate() {
        super.onCreate()
        LanguageManager.applyStored(this)
        // 初始化 XUI
        XUI.init(this)
        // Release 包关闭 XUI 调试输出，避免把请求和用户上下文写入 Logcat。
        XUI.debug(BuildConfig.DEBUG)
        val publishableKey = getString(com.weightloss.betting.R.string.stripe_publishable_key)
        if (publishableKey.isNotBlank() && !publishableKey.contains("replace_me")) {
            PaymentConfiguration.init(this, publishableKey)
        }
    }
}
