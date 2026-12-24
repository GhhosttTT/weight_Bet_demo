package com.weightloss.betting.ui.settlement

import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.activity.viewModels
import com.weightloss.betting.data.model.SettlementSelectionStatus
import com.weightloss.betting.data.model.canSubmitChoice
import com.weightloss.betting.databinding.ActivitySettlementBinding
import com.weightloss.betting.ui.base.BaseActivity
import com.weightloss.betting.ui.plan.PlanDetailActivity
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class SettlementActivity : BaseActivity() {
    private lateinit var binding: ActivitySettlementBinding
    private val viewModel: SettlementViewModel by viewModels()
    private var planId: String? = null
    private var latestStatus: SettlementSelectionStatus? = null
    private var draftRound: Int? = null
    private var clearingDraft = false
    private var hasLeftScreen = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivitySettlementBinding.inflate(layoutInflater)
        setContentView(binding.root)
        planId = intent.getStringExtra("PLAN_ID")
        if (planId.isNullOrBlank()) {
            Toast.makeText(this, "计划 ID 无效", Toast.LENGTH_SHORT).show()
            finish()
            return
        }

        setSupportActionBar(binding.toolbar)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.btnSubmit.setOnClickListener { submit() }
        // Never restore a previous screen instance's unbound radio draft.
        binding.rgSelf.isSaveFromParentEnabled = false
        binding.rgOpponent.isSaveFromParentEnabled = false
        binding.rgSelf.setOnCheckedChangeListener { _, _ -> recordDraftChoice() }
        binding.rgOpponent.setOnCheckedChangeListener { _, _ -> recordDraftChoice() }
        binding.btnDispute.setOnClickListener { showDisputeDialog() }
        binding.btnShareAchievement.setOnClickListener {
            planId?.let { id -> startActivity(android.content.Intent(this, PlanDetailActivity::class.java).putExtra("PLAN_ID", id)) }
        }
        viewModel.state.observe(this) { render(it) }
        viewModel.disputeState.observe(this) { renderDispute(it) }
        viewModel.load(planId!!)
    }

    override fun onPause() {
        hasLeftScreen = true
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        if (hasLeftScreen) {
            planId?.takeIf { it.isNotBlank() }?.let(viewModel::load)
        }
    }

    private fun submit() {
        if (!binding.btnSubmit.isEnabled) return
        val expectedRound = draftRound ?: return
        val selfSelected = when (binding.rgSelf.checkedRadioButtonId) {
            binding.rbSelfAchieved.id -> true
            binding.rbSelfNotAchieved.id -> false
            else -> null
        }
        val opponentSelected = when (binding.rgOpponent.checkedRadioButtonId) {
            binding.rbOpponentAchieved.id -> true
            binding.rbOpponentNotAchieved.id -> false
            else -> null
        }
        if (selfSelected == null || opponentSelected == null) {
            Toast.makeText(this, "请先选择双方成果", Toast.LENGTH_SHORT).show()
            return
        }
        viewModel.submit(planId!!, selfSelected, opponentSelected, expectedRound)
    }

    private fun clearDraft() {
        clearingDraft = true
        draftRound = null
        binding.rgSelf.clearCheck()
        binding.rgOpponent.clearCheck()
        binding.btnSubmit.isEnabled = false
        clearingDraft = false
    }

    private fun recordDraftChoice() {
        if (clearingDraft) return
        val status = (viewModel.state.value as? SettlementState.Ready)?.status ?: return
        if (status.planId != planId || !status.canSubmitChoice) return
        if (draftRound == null) draftRound = status.currentRound
        updateSubmitAvailability(status)
    }

    private fun updateSubmitAvailability(status: SettlementSelectionStatus) {
        binding.btnSubmit.isEnabled = status.planId == planId && status.canSubmitChoice &&
            draftRound == status.currentRound &&
            binding.rgSelf.checkedRadioButtonId in listOf(binding.rbSelfAchieved.id, binding.rbSelfNotAchieved.id) &&
            binding.rgOpponent.checkedRadioButtonId in listOf(binding.rbOpponentAchieved.id, binding.rbOpponentNotAchieved.id)
    }

    private fun render(state: SettlementState) {
        when (state) {
            is SettlementState.Loading -> {
                binding.progressBar.visibility = View.VISIBLE
                binding.btnSubmit.isEnabled = false
                binding.btnDispute.visibility = View.GONE
                binding.btnShareAchievement.visibility = View.GONE
                binding.tvDisputeStatus.visibility = View.GONE
                setChoiceEnabled(false)
            }
            is SettlementState.Ready -> {
                binding.progressBar.visibility = View.GONE
                if (state.roundChanged || draftRound != null && draftRound != state.status.currentRound ||
                    !state.status.canSubmitChoice) clearDraft()
                if (state.roundChanged) Toast.makeText(this, "轮次已更新，请重新选择", Toast.LENGTH_LONG).show()
                updateStatus(state.status)
                updateDisputeUI(state.status)
                updateAchievementShareUI(state.status)
                updateSubmitAvailability(state.status)
                setChoiceEnabled(state.status.planId == planId && state.status.canSubmitChoice)
            }
            is SettlementState.Submitted -> {
                clearDraft()
                binding.progressBar.visibility = View.GONE
                binding.btnSubmit.isEnabled = false
                setChoiceEnabled(false)
                if (state.status != null) {
                    updateStatus(state.status)
                    updateDisputeUI(state.status)
                    updateAchievementShareUI(state.status)
                } else {
                    binding.tvStatus.text = "结算选择已提交，状态刷新失败，请返回后重新打开"
                }
                Toast.makeText(this, "结算选择已提交，等待对手确认", Toast.LENGTH_SHORT).show()
            }
            is SettlementState.Error -> {
                binding.progressBar.visibility = View.GONE
                clearDraft()
                latestStatus = null
                binding.btnSubmit.isEnabled = false
                binding.btnDispute.visibility = View.GONE
                binding.btnShareAchievement.visibility = View.GONE
                binding.tvDisputeStatus.visibility = View.GONE
                setChoiceEnabled(false)
                Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun updateStatus(status: SettlementSelectionStatus) {
        latestStatus = status
        binding.tvRound.text = "第 ${status.currentRound} 轮"
        binding.tvStatus.text = when {
            status.settlementCompleted -> "结算已完成"
            status.inArbitration -> "双方多轮选择不一致，已进入仲裁"
            status.matched -> "双方选择已匹配，等待系统结算"
            status.creatorSubmitted && status.participantSubmitted -> "双方已提交，系统正在匹配结果"
            status.creatorSubmitted || status.participantSubmitted -> "一方已提交，等待另一方提交"
            else -> "请选择双方成果后提交"
        }
    }

    private fun updateDisputeUI(status: SettlementSelectionStatus) {
        val settlementId = status.settlementId
        if (!status.settlementCompleted || settlementId.isNullOrBlank()) {
            binding.btnDispute.visibility = View.GONE
            binding.tvDisputeStatus.visibility = View.GONE
            return
        }

        binding.btnDispute.visibility = View.VISIBLE
        binding.tvDisputeStatus.visibility = View.VISIBLE
        val disputeStatus = status.disputeStatus
        if (disputeStatus.isNullOrBlank()) {
            binding.btnDispute.isEnabled = true
            binding.btnDispute.text = "反馈结算问题"
            binding.tvDisputeStatus.text = "对结算结果有疑问？可提交争议，后台审核后会更新状态。"
        } else {
            binding.btnDispute.isEnabled = false
            binding.btnDispute.text = "争议已提交"
            val defaultLabel = mapOf(
                "pending" to "待处理",
                "under_review" to "审核中",
                "resolved" to "已解决",
                "rejected" to "已拒绝"
            )[disputeStatus] ?: disputeStatus
            val label = if (disputeStatus == "resolved" && status.disputeRefundAmount == null) {
                "审核通过，补偿待处理"
            } else defaultLabel
            val notes = status.disputeAdminNotes?.takeIf { it.isNotBlank() }
                ?.let { "\n管理员备注：$it" } ?: ""
            val due = status.disputeReviewDueAt?.let { "\n预计处理截止：$it" } ?: ""
            val refund = status.disputeRefundAmount?.let {
                if (status.disputeRefundMethod == "stripe_original") {
                    val refundLabel = when (status.disputeRefundStatus) {
                        "pending" -> "处理中"
                        "succeeded" -> "已完成"
                        "failed" -> "失败，后台将改用站内补偿或人工处理"
                        else -> "待确认"
                    }
                    "\n原路退款 ¥${String.format(java.util.Locale.US, "%.2f", it)}，状态：$refundLabel"
                } else {
                    "\n已补偿 ¥${String.format(java.util.Locale.US, "%.2f", it)}，已入账户余额"
                }
            } ?: ""
            binding.tvDisputeStatus.text = "争议状态：$label$due$refund$notes"
        }
    }

    private fun updateAchievementShareUI(status: SettlementSelectionStatus) {
        binding.btnShareAchievement.visibility = if (status.settlementCompleted && status.currentUserAchieved == true) View.VISIBLE else View.GONE
    }

    private fun showDisputeDialog() {
        val settlementId = latestStatus?.settlementId ?: return
        val input = EditText(this).apply {
            hint = "请描述结算问题（至少10个字）"
            minLines = 4
            gravity = Gravity.TOP
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
        }
        val dialog = AlertDialog.Builder(this)
            .setTitle("反馈结算问题")
            .setView(input)
            .setNegativeButton("取消", null)
            .setPositiveButton("提交", null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val reason = input.text.toString().trim()
                if (reason.length < 10) {
                    input.error = "至少填写10个字"
                    return@setOnClickListener
                }
                dialog.dismiss()
                viewModel.submitDispute(settlementId, reason)
            }
        }
        dialog.show()
    }

    private fun renderDispute(state: DisputeState) {
        when (state) {
            DisputeState.Idle -> Unit
            DisputeState.Submitting -> {
                binding.btnDispute.isEnabled = false
                binding.btnDispute.text = "提交中…"
            }
            is DisputeState.Success -> {
                binding.btnDispute.isEnabled = false
                binding.btnDispute.text = "争议已提交"
                binding.tvDisputeStatus.visibility = View.VISIBLE
                binding.tvDisputeStatus.text = "争议状态：待处理"
                planId?.let { viewModel.load(it) }
            }
            is DisputeState.Error -> {
                binding.btnDispute.isEnabled = true
                binding.btnDispute.text = "反馈结算问题"
                Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun setChoiceEnabled(enabled: Boolean) {
        binding.rgSelf.isEnabled = enabled
        binding.rgOpponent.isEnabled = enabled
        for (index in 0 until binding.rgSelf.childCount) {
            binding.rgSelf.getChildAt(index).isEnabled = enabled
        }
        for (index in 0 until binding.rgOpponent.childCount) {
            binding.rgOpponent.getChildAt(index).isEnabled = enabled
        }
    }

    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }
}
