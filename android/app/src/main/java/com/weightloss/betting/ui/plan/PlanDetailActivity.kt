package com.weightloss.betting.ui.plan

import android.os.Bundle
import android.content.Intent
import android.view.View
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import com.weightloss.betting.R
import com.weightloss.betting.databinding.ActivityPlanDetailBinding
import com.weightloss.betting.databinding.DialogAchievementShareBinding
import com.weightloss.betting.ui.base.BaseActivity
import com.weightloss.betting.ui.checkin.CheckInActivity
import com.weightloss.betting.ui.checkin.ProgressActivity
import com.weightloss.betting.ui.checkin.CheckInHistoryActivity
import com.weightloss.betting.ui.social.CommentsActivity
import com.weightloss.betting.ui.settlement.SettlementActivity
import dagger.hilt.android.AndroidEntryPoint
import java.text.SimpleDateFormat
import java.util.*

@AndroidEntryPoint
class PlanDetailActivity : BaseActivity() {
    companion object {
        const val EXTRA_FROM_INVITATION = "from_invitation"
    }

    private var fromInvitation = false
    private var showingPendingInvitation = false
    
    private lateinit var binding: ActivityPlanDetailBinding
    private val viewModel: PlanDetailViewModel by viewModels()
    private val abandonViewModel: AbandonPlanViewModel by viewModels()
    
    private val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.getDefault())
    private var planId: String? = null
    private var planStatus: String? = null
    private var isPlanMember = false
    private var detailResumed = false
    private var deadlineAtMillis: Long? = null
    private var deadlineRefresh: Job? = null
    private var abandonDialog: AlertDialog? = null
    private var pendingInitialWeight: String? = null
    private var pendingTargetWeight: String? = null

    private val shareLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == RESULT_OK) {
            pendingShareToken?.let { viewModel.recordResultShareClick(it, growthAnonymousId()) }
        }
        pendingShareToken = null
    }
    private var pendingShareToken: String? = null

    private fun growthAnonymousId(): String {
        val preferences = getSharedPreferences("growth_attribution", MODE_PRIVATE)
        return preferences.getString("anonymous_id", null) ?: UUID.randomUUID().toString().also {
            preferences.edit().putString("anonymous_id", it).apply()
        }
    }

    private val settlementLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        planId?.let { viewModel.loadPlanDetail(it, forceRefresh = true) }
    }

    private val chargeLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode != RESULT_OK) return@registerForActivityResult
        val initialWeight = pendingInitialWeight
        val targetWeight = pendingTargetWeight
        val id = planId
        if (id.isNullOrBlank() || initialWeight.isNullOrBlank() || targetWeight.isNullOrBlank()) {
            Toast.makeText(this, "充值完成，但缺少计划体重信息，请重新提交", Toast.LENGTH_LONG).show()
            return@registerForActivityResult
        }
        viewModel.acceptPlan(id, initialWeight, targetWeight)
    }
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityPlanDetailBinding.inflate(layoutInflater)
        setContentView(binding.root)
        
        planId = intent.getStringExtra("PLAN_ID")
        fromInvitation = intent.getBooleanExtra(EXTRA_FROM_INVITATION, false)
        
        if (planId == null) {
            Toast.makeText(this, "计划ID无效", Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        
        setupToolbar()
        setupObservers()
        setupListeners()
        
        // 强制从服务器刷新，获取最新的用户信息
        viewModel.loadPlanDetail(planId!!, forceRefresh = true)
    }
    
    override fun onResume() {
        super.onResume()
        detailResumed = true
        planId?.let { id ->
            renderSettlementActions(viewModel.canOpenSettlement.value == true)
            scheduleDeadlineRefresh()
            viewModel.refreshSettlementAvailability(id)
            if (showingPendingInvitation && viewModel.acceptPlanState.value !is AcceptPlanState.Loading) {
                viewModel.loadPlanDetail(id, forceRefresh = true)
            }
        }
    }

    override fun onPause() {
        detailResumed = false
        deadlineRefresh?.cancel()
        viewModel.cancelSettlementAvailabilityRefresh()
        super.onPause()
    }

    private fun scheduleDeadlineRefresh() {
        deadlineRefresh?.cancel()
        if (planStatus != "active" || !isPlanMember ||
            !detailResumed ||
            viewModel.canOpenSettlement.value == true
        ) return
        val remaining = (deadlineAtMillis ?: return) - System.currentTimeMillis()
        if (remaining <= 0) return
        deadlineRefresh = lifecycleScope.launch {
            delay(remaining + 150L)
            // A device clock can only hide outdated actions. Opening settlement still
            // requires the server to confirm that this participant can start it.
            renderSettlementActions(viewModel.canOpenSettlement.value == true)
            planId?.let(viewModel::refreshSettlementAvailability)
        }
    }

    private fun mayShowActiveActions(): Boolean =
        planStatus == "active" && isPlanMember &&
            viewModel.canOpenSettlement.value != true &&
            deadlineAtMillis?.let { System.currentTimeMillis() < it } == true

    private fun setupToolbar() {
        setSupportActionBar(binding.toolbar)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
    }
    
    private fun setupObservers() {
        viewModel.canOpenSettlement.observe(this, ::renderSettlementActions)
        viewModel.planDetailState.observe(this) { state ->
            when (state) {
                is PlanDetailState.Loading -> {
                    binding.progressBar.visibility = View.VISIBLE
                    binding.layoutContent.visibility = View.GONE
                    binding.layoutPlanError.visibility = View.GONE
                    planStatus = null
                    isPlanMember = false
                    deadlineAtMillis = null
                    deadlineRefresh?.cancel()
                }
                is PlanDetailState.Success -> {
                    binding.progressBar.visibility = View.GONE
                    binding.layoutContent.visibility = View.VISIBLE
                    binding.layoutPlanError.visibility = View.GONE
                    planStatus = state.plan.status
                    deadlineAtMillis = state.plan.endDate.time
                    displayPlanDetail(state.plan)
                    renderSettlementActions(viewModel.canOpenSettlement.value == true)
                    scheduleDeadlineRefresh()
                }
                is PlanDetailState.Error -> {
                    binding.progressBar.visibility = View.GONE
                    binding.layoutContent.visibility = View.GONE
                    binding.tvPlanError.text = if (state.missingOrForbidden &&
                        (fromInvitation || showingPendingInvitation)
                    ) {
                        "这个邀请已撤回、过期或已处理，无法打开。请返回。"
                    } else {
                        state.message
                    }
                    binding.btnRetryPlanDetail.visibility = if (state.canRetry) View.VISIBLE else View.GONE
                    binding.btnRetryPlanDetail.text = if (viewModel.acceptPlanState.value is AcceptPlanState.VerifyAcceptance ||
                        viewModel.isCheckingCreatorReview()
                    ) {
                        "查询最新状态"
                    } else {
                        getString(R.string.plan_retry_loading)
                    }
                    binding.layoutPlanError.visibility = View.VISIBLE
                }
            }
        }
        
        viewModel.acceptPlanState.observe(this) { state ->
            when (state) {
                is AcceptPlanState.Idle -> {
                    // Do nothing
                }
                is AcceptPlanState.Loading -> {
                    binding.btnAccept.isEnabled = false
                    binding.btnReject.isEnabled = false
                }
                is AcceptPlanState.Rejected -> {
                    binding.layoutAcceptPlan.visibility = View.GONE
                    binding.layoutConfirmPlan.visibility = View.GONE
                    if (state.asInvitee) {
                        Toast.makeText(this, "已拒绝邀请", Toast.LENGTH_SHORT).show()
                        finish()
                    } else {
                        Toast.makeText(this, "已拒绝参与申请", Toast.LENGTH_SHORT).show()
                        planId?.let { viewModel.loadPlanDetail(it, forceRefresh = true) }
                    }
                }
                is AcceptPlanState.PaymentRequired -> {
                    binding.btnAccept.isEnabled = true
                    binding.btnReject.isEnabled = true
                    // 调起充值界面
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                    planId?.let { id ->
                        val intent = Intent(this, com.weightloss.betting.ui.payment.ChargeActivity::class.java)
                        intent.putExtra("required_amount", state.requiredAmount)
                        intent.putExtra("plan_id", id)
                        chargeLauncher.launch(intent)
                    }
                }
                is AcceptPlanState.VerifyAcceptance -> {
                    pendingInitialWeight = null
                    pendingTargetWeight = null
                    binding.etParticipantInitialWeight.text?.clear()
                    binding.etParticipantTargetWeight.text?.clear()
                    binding.layoutAcceptPlan.visibility = View.GONE
                }
                is AcceptPlanState.InvitationUnavailable -> {
                    binding.layoutAcceptPlan.visibility = View.GONE
                    viewModel.showInvitationUnavailable()
                }
                is AcceptPlanState.Error -> {
                    binding.btnAccept.isEnabled = true
                    binding.btnReject.isEnabled = true
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                }
            }
        }
        
        viewModel.revokePlanState.observe(this) { state ->
            when (state) {
                is RevokePlanState.Idle -> {
                    // Do nothing
                }
                is RevokePlanState.Loading -> {
                    binding.btnRevokePlan.isEnabled = false
                }
                is RevokePlanState.Success -> {
                    Toast.makeText(this, "计划已撤销，赌金已退还", Toast.LENGTH_SHORT).show()
                    finish()
                }
                is RevokePlanState.Error -> {
                    binding.btnRevokePlan.isEnabled = true
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                }
            }
        }
        
        viewModel.sharePlanState.observe(this) { state ->
            when (state) {
                SharePlanState.Idle -> binding.btnSharePlan.isEnabled = true
                SharePlanState.Loading -> binding.btnSharePlan.isEnabled = false
                is SharePlanState.Success -> {
                    binding.btnSharePlan.isEnabled = true
                    binding.btnRevokeAchievementShare.visibility = View.VISIBLE
                    viewModel.consumeResultShare()
                    sharePlanLink(state.shareUrl)
                }
                is SharePlanState.Error -> {
                    binding.btnSharePlan.isEnabled = true
                    viewModel.consumeResultShare()
                    Toast.makeText(this, state.message, Toast.LENGTH_SHORT).show()
                }
            }
        }
        viewModel.revokeAchievementShareState.observe(this) { state ->
            when (state) {
                is RevokeAchievementShareState.Loading -> binding.btnRevokeAchievementShare.isEnabled = false
                is RevokeAchievementShareState.Success -> {
                    binding.btnRevokeAchievementShare.isEnabled = true
                    binding.btnRevokeAchievementShare.visibility = View.GONE
                    Toast.makeText(this, "成果分享已关闭", Toast.LENGTH_SHORT).show()
                }
                is RevokeAchievementShareState.Error -> {
                    binding.btnRevokeAchievementShare.isEnabled = true
                    Toast.makeText(this, state.message, Toast.LENGTH_SHORT).show()
                }
                else -> Unit
            }
        }
        
        setupAbandonObservers()
    }
    
    private fun setupAbandonObservers() {
        abandonViewModel.abandonState.observe(this) { state ->
            when (state) {
                is AbandonState.Loading -> {
                    binding.btnAbandonPlan.isEnabled = false
                }
                is AbandonState.Success -> {
                    Toast.makeText(this, state.result.message, Toast.LENGTH_SHORT).show()
                    finish()
                }
                is AbandonState.Error -> {
                    binding.btnAbandonPlan.isEnabled = true
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }
    
    private fun renderSettlementActions(available: Boolean) {
        val active = planStatus == "active" && isPlanMember
        val actionsAllowed = active && mayShowActiveActions()
        binding.btnOpenSettlement.visibility = if (active && available) View.VISIBLE else View.GONE
        binding.btnRefreshPlanStatus.visibility =
            if (active && !available && !actionsAllowed) View.VISIBLE else View.GONE
        binding.btnCheckIn.visibility = if (actionsAllowed) View.VISIBLE else View.GONE
        binding.btnAbandonPlan.visibility = if (actionsAllowed) View.VISIBLE else View.GONE
        if (!actionsAllowed) abandonDialog?.dismiss()
        if (active) {
            binding.tvStatus.text = getString(
                when {
                    available -> R.string.plan_status_awaiting_settlement
                    actionsAllowed -> R.string.plan_status_in_progress
                    else -> R.string.plan_status_recheck
                }
            )
        }
    }

    private fun displayPlanDetail(plan: com.weightloss.betting.data.model.BettingPlan) {
        binding.tvStatus.text = when (plan.status) {
            "pending" -> "待接受"
            "waiting_double_check" -> "待二次确认"
            "active" -> "进行中"
            "completed" -> "已完成"
            "cancelled" -> "已取消"
            "rejected" -> "已拒绝"
            "expired" -> "已过期"
            else -> plan.status
        }
        
        binding.tvBetAmount.text = "¥${plan.betAmount}"
        binding.tvDateRange.text = "${dateFormat.format(plan.startDate)} 至 ${dateFormat.format(plan.endDate)}"
        
        // Display creator info
        binding.tvCreatorNickname.text = plan.creatorNickname ?: "未知用户"
        binding.tvCreatorEmail.text = plan.creatorEmail ?: ""
        
        if (plan.creatorInitialWeight != null && plan.creatorTargetWeight != null) {
            val weightLoss = plan.creatorInitialWeight - plan.creatorTargetWeight
            binding.tvCreatorGoal.text = "${plan.creatorInitialWeight}kg → ${plan.creatorTargetWeight}kg (减重${weightLoss}kg)"
        } else {
            binding.tvCreatorGoal.text = "待设置"
        }
        
        // Display participant info if exists
        if (plan.participantId != null) {
            binding.tvParticipantLabel.visibility = View.VISIBLE
            binding.layoutParticipantInfo.visibility = View.VISIBLE
            
            binding.tvParticipantNickname.text = plan.participantNickname ?: "未知用户"
            binding.tvParticipantEmail.text = plan.participantEmail ?: ""
            
            if (plan.participantInitialWeight != null && plan.participantTargetWeight != null) {
                val weightLoss = plan.participantInitialWeight - plan.participantTargetWeight
                binding.tvParticipantGoal.text = "${plan.participantInitialWeight}kg → ${plan.participantTargetWeight}kg (减重${weightLoss}kg)"
            } else {
                binding.tvParticipantGoal.text = "待设置"
            }
        } else {
            binding.tvParticipantLabel.visibility = View.GONE
            binding.layoutParticipantInfo.visibility = View.GONE
        }
        
        binding.tvDescription.text = plan.description ?: "无描述"
        
        val userId = viewModel.getCurrentUserId()
        val isCreator = userId.isNotBlank() && plan.creatorId == userId
        val isParticipant = userId.isNotBlank() && plan.participantId == userId
        isPlanMember = isCreator || isParticipant
        val canUseActivePlan = isPlanMember && plan.status == "active"
        val canReadArchive = isPlanMember && plan.status == "completed"
        binding.btnCheckIn.visibility = if (canUseActivePlan) View.VISIBLE else View.GONE
        binding.btnProgress.visibility = if (canUseActivePlan) View.VISIBLE else View.GONE
        val recordsVisibility = if (canUseActivePlan || canReadArchive) View.VISIBLE else View.GONE
        binding.btnCheckInHistory.visibility = recordsVisibility
        binding.btnComments.visibility = recordsVisibility
        binding.btnComments.text = getString(
            if (canReadArchive) R.string.plan_view_archived_comments else R.string.plan_view_comments
        )

        binding.btnInviteFriend.visibility =
            if (plan.status == "pending" && plan.participantId == null && isCreator) View.VISIBLE else View.GONE

        val currentUserAchieved = (isCreator && plan.creatorAchieved == true) ||
            (isParticipant && plan.participantAchieved == true)
        val canShareAchievement = (isCreator || isParticipant) && plan.status == "completed" && currentUserAchieved
        binding.btnSharePlan.visibility = if (canShareAchievement) View.VISIBLE else View.GONE
        binding.btnRevokeAchievementShare.visibility = if (canShareAchievement) View.VISIBLE else View.GONE
        
        // Show abandon button ONLY for active plans (not for pending plans)
        if (canUseActivePlan) {
            binding.btnAbandonPlan.visibility = View.VISIBLE
            binding.btnAbandonPlan.text = "放弃计划 (失去赌金)"
        } else {
            binding.btnAbandonPlan.visibility = View.GONE
        }
        
        // Show revoke button for creator when plan is pending
        if (plan.status == "pending" && plan.creatorId == viewModel.getCurrentUserId()) {
            binding.btnRevokePlan.visibility = View.VISIBLE
        } else {
            binding.btnRevokePlan.visibility = View.GONE
        }
        
        // Show confirm/reject buttons for creator when participant has accepted
        if (plan.status == "waiting_double_check" && 
            plan.creatorId == viewModel.getCurrentUserId() && 
            plan.participantId != null) {
            binding.layoutConfirmPlan.visibility = View.VISIBLE
        } else {
            binding.layoutConfirmPlan.visibility = View.GONE
        }
        
        // Show accept/reject buttons for pending plans when current user is the participant (not creator)
        // participantId is null means the invitee hasn't accepted yet
        // Only show if current user is NOT the creator
        showingPendingInvitation = plan.status == "pending" && plan.participantId == null && !isCreator
        if (showingPendingInvitation) {
            binding.btnAccept.isEnabled = viewModel.acceptPlanState.value !is AcceptPlanState.Loading
            binding.btnReject.isEnabled = binding.btnAccept.isEnabled
            binding.layoutAcceptPlan.visibility = View.VISIBLE
        } else {
            binding.layoutAcceptPlan.visibility = View.GONE
        }
    }
    
    private fun setupListeners() {
        binding.btnBackFromPlanError.setOnClickListener { finish() }
        binding.btnRetryPlanDetail.setOnClickListener {
            planId?.let {
                if (viewModel.isCheckingCreatorReview()) {
                    viewModel.verifyCreatorReview(it)
                } else if (viewModel.acceptPlanState.value is AcceptPlanState.VerifyAcceptance) {
                    viewModel.verifyAcceptance(it)
                } else {
                    viewModel.loadPlanDetail(it, forceRefresh = true)
                }
            }
        }
        binding.btnRefreshPlanStatus.setOnClickListener {
            planId?.let { id ->
                viewModel.loadPlanDetail(id, forceRefresh = true)
                viewModel.refreshSettlementAvailability(id)
            }
        }
        binding.btnCheckIn.setOnClickListener {
            if (!mayShowActiveActions()) {
                renderSettlementActions(viewModel.canOpenSettlement.value == true)
                planId?.let(viewModel::refreshSettlementAvailability)
                return@setOnClickListener
            }
            planId?.let { id ->
                val intent = Intent(this, CheckInActivity::class.java)
                intent.putExtra("PLAN_ID", id)
                intent.putExtra(CheckInActivity.EXTRA_FROM_PLAN_DETAIL, true)
                startActivity(intent)
            }
        }

        binding.btnProgress.setOnClickListener {
            planId?.let { id ->
                startActivity(Intent(this, ProgressActivity::class.java).apply {
                    putExtra("PLAN_ID", id)
                })
            }
        }

        binding.btnCheckInHistory.setOnClickListener {
            planId?.let { id ->
                startActivity(Intent(this, CheckInHistoryActivity::class.java).apply {
                    putExtra("PLAN_ID", id)
                })
            }
        }

        binding.btnComments.setOnClickListener {
            planId?.let { id ->
                startActivity(Intent(this, CommentsActivity::class.java).apply {
                    putExtra("PLAN_ID", id)
                    putExtra(CommentsActivity.EXTRA_READ_ONLY, planStatus == "completed")
                })
            }
        }
        
        binding.btnInviteFriend.setOnClickListener {
            planId?.let { id ->
                InviteFriendDialog.newInstance(id).show(
                    supportFragmentManager,
                    "InviteFriendDialog"
                )
            }
        }
            
        binding.btnAbandonPlan.setOnClickListener {
            if (mayShowActiveActions()) {
                planStatus?.let(::showAbandonConfirmation)
            } else {
                renderSettlementActions(viewModel.canOpenSettlement.value == true)
                planId?.let(viewModel::refreshSettlementAvailability)
            }
        }
        
        binding.btnRevokePlan.setOnClickListener {
            planId?.let { id ->
                showRevokeConfirmation()
            }
        }
        
        binding.btnConfirmPlan.setOnClickListener {
            val id = planId ?: return@setOnClickListener
            AlertDialog.Builder(this)
                .setTitle(R.string.plan_confirm_start_title)
                .setMessage(R.string.plan_confirm_start_message)
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(R.string.plan_confirm_start_action) { _, _ ->
                    viewModel.confirmPlan(id)
                }
                .show()
        }
        binding.btnOpenSettlement.setOnClickListener {
            if (viewModel.canOpenSettlement.value != true) return@setOnClickListener
            val id = planId ?: return@setOnClickListener
            settlementLauncher.launch(Intent(this, SettlementActivity::class.java).putExtra("PLAN_ID", id))
        }
        
        binding.btnRejectParticipant.setOnClickListener {
            val id = planId ?: return@setOnClickListener
            AlertDialog.Builder(this)
                .setTitle(R.string.plan_cancel_before_start_title)
                .setMessage(R.string.plan_cancel_before_start_message)
                .setNegativeButton(R.string.plan_keep_before_start, null)
                .setPositiveButton(R.string.plan_cancel_before_start_action) { _, _ ->
                    viewModel.cancelUnstartedPlan(id)
                }
                .show()
        }
        
        binding.btnAccept.setOnClickListener {
            val initialWeight = binding.etParticipantInitialWeight.text.toString()
            val targetWeight = binding.etParticipantTargetWeight.text.toString()
            
            if (initialWeight.isBlank()) {
                Toast.makeText(this, "请输入初始体重", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            
            if (targetWeight.isBlank()) {
                Toast.makeText(this, "请输入目标体重", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            
            pendingInitialWeight = initialWeight
            pendingTargetWeight = targetWeight
            viewModel.acceptPlan(planId!!, initialWeight, targetWeight)
        }
        
        binding.btnReject.setOnClickListener {
            confirmRejection()
        }
        binding.btnSharePlan.setOnClickListener {
            showAchievementShareDialog()
        }
        binding.btnRevokeAchievementShare.setOnClickListener {
            val id = planId ?: return@setOnClickListener
            AlertDialog.Builder(this)
                .setTitle("关闭成果分享？")
                .setMessage("关闭后，已经发出的成果链接将立即失效。之后仍可以重新生成新的分享链接。")
                .setNegativeButton("取消", null)
                .setPositiveButton("关闭分享") { _, _ -> viewModel.revokeResultShare(id) }
                .show()
        }
    }

    private fun confirmRejection() {
        val id = planId ?: return
        AlertDialog.Builder(this)
            .setTitle(R.string.plan_reject_confirm_title)
            .setMessage(R.string.plan_reject_confirm_message)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.plan_reject_confirm_action) { _, _ -> viewModel.rejectPlan(id, asInvitee = showingPendingInvitation) }
            .show()
    }

    private fun showAchievementShareDialog() {
        val id = planId ?: return
        val dialogBinding = DialogAchievementShareBinding.inflate(layoutInflater)
        AlertDialog.Builder(this)
            .setTitle(R.string.achievement_share_title)
            .setView(dialogBinding.root)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.achievement_share_create_link) { _, _ ->
                val mode = when (dialogBinding.shareVisibility.checkedRadioButtonId) {
                    R.id.shareWeightLoss -> "metric"
                    R.id.shareCompletion -> "completion"
                    else -> return@setPositiveButton
                }
                viewModel.createResultShare(id, mode)
            }
            .show()
    }

    private fun sharePlanLink(path: String) {
        val link = if (path.contains("?")) {
            "$path&utm_source=android_share&utm_campaign=achievement_result"
        } else {
            "$path?utm_source=android_share&utm_campaign=achievement_result"
        }
        pendingShareToken = link.substringBeforeLast("/landing").substringAfterLast('/')
        shareLauncher.launch(Intent.createChooser(Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, "我完成了这场减重目标：$link")
        }, "分享我的成果"))
    }
    
    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }
    
    /**
     * 显示放弃计划确认对话框
     */
    private fun showAbandonConfirmation(planStatus: String) {
        val message = if (planStatus == "pending") {
            "确定要放弃这个计划吗？\n\n放弃后您的赌金将全额退还。"
        } else {
            "确定要放弃这个进行中的计划吗？\n\n警告：放弃后您将失去赌金，对方将获得全部赌金！"
        }
        
        val dialog = AlertDialog.Builder(this)
            .setTitle("确认放弃计划")
            .setMessage(message)
            .setIcon(android.R.drawable.ic_dialog_alert)
            .setNegativeButton("取消", null)
            .setPositiveButton("确定放弃") { _, _ ->
                if (mayShowActiveActions()) {
                    planId?.let { id -> abandonViewModel.abandonPlan(id, confirmation = true) }
                } else {
                    renderSettlementActions(viewModel.canOpenSettlement.value == true)
                    planId?.let(viewModel::refreshSettlementAvailability)
                }
            }
            .create()
        abandonDialog = dialog
        dialog.setOnDismissListener { if (abandonDialog === dialog) abandonDialog = null }
        dialog.show()
    }
    
    /**
     * 显示撤销计划确认对话框
     */
    private fun showRevokeConfirmation() {
        val message = "确定要撤销这个计划吗？\n\n撤销后您和参与者的赌金都将全额退还。"
        
        androidx.appcompat.app.AlertDialog.Builder(this)
            .setTitle("确认撤销计划")
            .setMessage(message)
            .setIcon(android.R.drawable.ic_dialog_alert)
            .setNegativeButton("取消", null)
            .setPositiveButton("确定撤销") { _, _ ->
                planId?.let { id ->
                    viewModel.revokePlan(id)
                }
            }
            .show()
    }
}
