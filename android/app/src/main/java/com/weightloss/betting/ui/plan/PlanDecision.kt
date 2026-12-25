package com.weightloss.betting.ui.plan

import com.weightloss.betting.data.model.BettingPlan
import com.weightloss.betting.data.model.PlanReceipt
import com.weightloss.betting.data.remote.NetworkException

enum class PlanDecision(val expected: String, val label: String, val warning: String, val success: String) {
    REVOKE("pending", "撤销邀请", "撤销未接受的计划并解冻你的金额？", "计划已撤销"),
    DECLINE("pending", "拒绝邀请", "确定拒绝这份邀请？", "已拒绝邀请"),
    CONFIRM("waiting_double_check", "确认生效", "确认好友的目标并开始计划？生效后不能再按等待规则退出。", "计划已生效"),
    CANCEL("waiting_double_check", "取消未生效计划", "取消后双方分别解冻。若计划已生效，此操作不会执行。", "计划已取消，双方金额已解冻"),
    EXIT("waiting_double_check", "退出等待", "退出后双方分别解冻。若好友已确认，不会自动放弃进行中的计划。", "已退出等待，双方金额已解冻"),
    ABANDON("active", "放弃进行中的计划", "放弃后你将失去自己的赌金，对方获得全部赌金。确定放弃？", "已放弃进行中的计划");

    fun warningFor(stake: Double): String {
        if (this != ABANDON) return warning
        return String.format(java.util.Locale.ROOT,
            "放弃后你将失去赌金 ¥%.2f，对方将获得双方赌金共 ¥%.2f。确定放弃？", stake, stake * 2)
    }

    fun allowed(plan: BettingPlan, owner: String): Boolean {
        if (owner.isBlank() || plan.status != expected) return false
        return when (this) {
            REVOKE -> plan.creatorId == owner && plan.participantId == null
            DECLINE -> plan.creatorId != owner && plan.participantId == null
            CONFIRM, CANCEL -> plan.creatorId == owner && plan.participantId != null
            EXIT -> plan.participantId == owner
            ABANDON -> plan.creatorId == owner || plan.participantId == owner
        }
    }
}

fun decisionFeedback(error: NetworkException, receipt: PlanReceipt?): String {
    val rejected = when (error) {
        is NetworkException.ServerError -> error.code in 400..499 && error.code != 408
        is NetworkException.ValidationError, is NetworkException.UnauthorizedError -> true
        else -> false
    }
    val outcome = if (rejected) "服务器未接受本次操作。" else "未收到确定结果，请勿重复提交。"
    val latest = when (receipt?.status) {
        "active" -> "计划当前已生效。退出等待不会自动转为放弃。"
        "waiting_double_check" -> "当前仍待确认。请重新打开计划核对后再决定。"
        "cancelled", "rejected" -> if (receipt.funds == "released") "计划已结束，你的金额已解冻。" else "计划已结束，请核对资金明细。"
        else -> "请返回计划列表刷新并核对资金明细。"
    }
    return outcome + latest
}

sealed class DecisionState {
    object Loading : DecisionState()
    data class Finished(val message: String) : DecisionState()
}
