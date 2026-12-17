package com.weightloss.betting.ui

import android.content.Intent
import android.content.SharedPreferences
import android.os.Bundle
import android.widget.Toast
import com.google.firebase.messaging.FirebaseMessaging
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.fragment.app.Fragment
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.weightloss.betting.R
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.local.OfflineSyncService
import com.weightloss.betting.data.repository.AuthRepository
import com.weightloss.betting.data.repository.BettingPlanRepository
import com.weightloss.betting.data.repository.NotificationRepository
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.databinding.ActivityMainBinding
import com.weightloss.betting.ui.checkin.CheckInActivity
import com.weightloss.betting.ui.main.HomeFragment
import com.weightloss.betting.ui.main.CoachFragment
import com.weightloss.betting.ui.plan.PlanDetailActivity
import com.weightloss.betting.ui.plan.PlanListActivity
import com.weightloss.betting.ui.plan.PlanListFragment
import com.weightloss.betting.ui.profile.ProfileActivity
import com.weightloss.betting.ui.profile.ProfileFragment
import com.weightloss.betting.ui.settlement.SettlementActivity
import com.weightloss.betting.util.EdgeSwipeBackHelper
import com.weightloss.betting.util.NotificationPermissionHelper
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * 主 Activity - 带底部导航
 */
@AndroidEntryPoint
class MainActivity : AppCompatActivity() {

    companion object {
        private const val PREF_NOTIFICATION_PERMISSION_REQUESTED = "notification_permission_requested"
    }
    
    @Inject
    lateinit var authRepository: AuthRepository
    
    @Inject
    lateinit var bettingPlanRepository: BettingPlanRepository
    
    @Inject
    lateinit var tokenManager: TokenManager

    @Inject
    lateinit var notificationRepository: NotificationRepository

    @Inject
    lateinit var offlineSyncService: OfflineSyncService
    
    private lateinit var binding: ActivityMainBinding
    private lateinit var prefs: SharedPreferences
    private var pendingActionsJob: Job? = null
    private var pendingDialog: AlertDialog? = null
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        
        // 初始化 SharedPreferences（用于记录已显示的弹窗）
        prefs = getSharedPreferences("main_activity_prefs", MODE_PRIVATE)
        requestNotificationPermissionIfNeeded()
        
        setupBottomNavigation()
        registerCurrentPushToken()
        
        // 默认显示首页
        if (savedInstanceState == null) {
            loadFragment(HomeFragment())
        }
        
        // 处理通知点击跳转
        handleNotificationIntent(intent)
        
        // 启用边缘滑动返回
        EdgeSwipeBackHelper.enableForFragmentActivity(this)
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (prefs.getBoolean(PREF_NOTIFICATION_PERMISSION_REQUESTED, false)) return
        prefs.edit().putBoolean(PREF_NOTIFICATION_PERMISSION_REQUESTED, true).apply()
        if (!NotificationPermissionHelper.hasNotificationPermission(this)) {
            NotificationPermissionHelper.requestNotificationPermission(this)
        }
    }

    override fun onResume() {
        super.onResume()
        // 与 iOS 前台恢复行为一致：返回主页面时重新拉取待处理操作，
        // 避免用户在弹窗处理后仍看不到下一条邀请或结算提醒。
        checkPendingActions()
        // Network may already be available when switching back to the owner
        // of queued records. Do not depend exclusively on a new network event.
        lifecycleScope.launch { offlineSyncService.syncPendingCheckIns() }
    }

    override fun onPause() {
        pendingActionsJob?.cancel()
        super.onPause()
    }

    private fun registerCurrentPushToken() {
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
            if (!task.isSuccessful || task.result.isNullOrBlank()) return@addOnCompleteListener
            CoroutineScope(Dispatchers.IO).launch {
                notificationRepository.registerDeviceToken(task.result)
            }
        }
    }
    
    private fun setupBottomNavigation() {
        binding.bottomNavigation.setOnItemSelectedListener { item ->
            when (item.itemId) {
                R.id.navigation_home -> {
                    loadFragment(HomeFragment())
                    true
                }
                R.id.navigation_coach -> {
                    loadFragment(CoachFragment())
                    true
                }
                R.id.navigation_plans -> {
                    loadFragment(PlanListFragment())
                    true
                }
                R.id.navigation_profile -> {
                    loadFragment(ProfileFragment())
                    true
                }
                else -> false
            }
        }
    }
    
    private fun loadFragment(fragment: Fragment) {
        supportFragmentManager.beginTransaction()
            .replace(R.id.navHostFragment, fragment)
            .commit()
    }
    
    private fun handleNotificationIntent(intent: Intent?) {
        intent?.let {
            val notificationType = it.getStringExtra("notification_type")
            val relatedId = it.getStringExtra("related_id")
            
            when (notificationType) {
                "invite", "plan_active" -> {
                    if (!relatedId.isNullOrBlank()) {
                        startActivity(Intent(this, PlanDetailActivity::class.java).apply {
                            putExtra("PLAN_ID", relatedId)
                        })
                    }
                }
                "settlement", "dispute_updated" -> {
                    if (!relatedId.isNullOrBlank()) {
                        startActivity(Intent(this, SettlementActivity::class.java).apply {
                            putExtra("PLAN_ID", relatedId)
                        })
                    }
                }
                "check_in_reminder" -> {
                    startActivity(Intent(this, CheckInActivity::class.java).apply {
                        if (!relatedId.isNullOrBlank()) putExtra("PLAN_ID", relatedId)
                    })
                }
            }
        }
    }
    
    private fun checkIn() {
        val intent = Intent(this, CheckInActivity::class.java)
        startActivity(intent)
    }
    
    private fun checkPendingActions() {
        if (pendingDialog?.isShowing == true) return
        pendingActionsJob?.cancel()
        pendingActionsJob = lifecycleScope.launch {
            val userId = tokenManager.getUserId() ?: return@launch
            val result = authRepository.getPendingActions()
            if (!lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) ||
                tokenManager.getUserId() != userId || pendingDialog?.isShowing == true) return@launch

            if (result !is NetworkResult.Success) return@launch
            // Different participants can receive a reminder for the same plan.
            fun key(kind: String, id: String) = "pending_action.$userId.$kind.$id"
            val actions = result.data
            actions.invitations.firstOrNull { !prefs.getBoolean(key("invite", it.id), false) }?.let {
                showPendingAction(
                    key("invite", it.id), it.planId, PlanDetailActivity::class.java,
                    "收到邀请", "请打开详情查看邀请是否仍然有效。", "查看详情", fromInvitation = true
                )
                return@launch
            }
            actions.doubleChecks.firstOrNull { !prefs.getBoolean(key("confirm", it.planId), false) }?.let {
                showPendingAction(
                    key("confirm", it.planId), it.planId, PlanDetailActivity::class.java,
                    "需要确认计划", "参与者已提交目标，请确认计划是否生效", "去确认"
                )
                return@launch
            }
            actions.settlements.firstOrNull { !prefs.getBoolean(key("settlement", it.planId), false) }?.let {
                showPendingAction(
                    key("settlement", it.planId), it.planId, SettlementActivity::class.java,
                    "计划结算提醒", "计划已到期。你也可以稍后从计划详情进入结算。", "去结算"
                )
            }
        }
    }

    private fun showPendingAction(
        shownKey: String,
        planId: String,
        target: Class<*>,
        title: String,
        message: String,
        action: String,
        fromInvitation: Boolean = false
    ) {
        var continueQueue = false
        val dialog = AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton(action) { _, _ ->
                prefs.edit().putBoolean(shownKey, true).apply()
                startActivity(Intent(this, target).putExtra("PLAN_ID", planId).apply {
                    if (fromInvitation) putExtra(PlanDetailActivity.EXTRA_FROM_INVITATION, true)
                })
            }
            .setNegativeButton("稍后再说") { _, _ ->
                prefs.edit().putBoolean(shownKey, true).apply()
                continueQueue = true
            }
            .create()
        pendingDialog = dialog
        dialog.setOnDismissListener {
            if (pendingDialog === dialog) pendingDialog = null
            if (continueQueue && lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                checkPendingActions()
            }
        }
        dialog.show()
    }
}
