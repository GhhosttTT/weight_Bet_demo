package com.weightloss.betting.data.model

import com.google.gson.annotations.SerializedName

data class SettlementChoiceRequest(
    @SerializedName("self_achieved") val selfAchieved: Boolean,
    @SerializedName("opponent_achieved") val opponentAchieved: Boolean,
    @SerializedName("expected_round") val expectedRound: Int
)

data class SettlementChoiceResponse(
    @SerializedName("id") val id: String,
    @SerializedName("plan_id") val planId: String,
    @SerializedName("user_id") val userId: String,
    @SerializedName("self_achieved") val selfAchieved: Boolean,
    @SerializedName("opponent_achieved") val opponentAchieved: Boolean,
    @SerializedName("round") val round: Int
)

data class SettlementSelectionStatus(
    @SerializedName("plan_id") val planId: String,
    @SerializedName("current_round") val currentRound: Int,
    @SerializedName("creator_submitted") val creatorSubmitted: Boolean,
    @SerializedName("participant_submitted") val participantSubmitted: Boolean,
    @SerializedName("current_user_submitted") val currentUserSubmitted: Boolean,
    @SerializedName("current_user_achieved") val currentUserAchieved: Boolean? = null,
    @SerializedName("matched") val matched: Boolean = false,
    @SerializedName("settlement_completed") val settlementCompleted: Boolean,
    @SerializedName("in_arbitration") val inArbitration: Boolean,
    @SerializedName("settlement_id") val settlementId: String? = null,
    @SerializedName("dispute_status") val disputeStatus: String? = null,
    @SerializedName("dispute_review_due_at") val disputeReviewDueAt: String? = null,
    @SerializedName("dispute_admin_notes") val disputeAdminNotes: String? = null,
    @SerializedName("dispute_refund_amount") val disputeRefundAmount: Double? = null,
    @SerializedName("dispute_refund_transaction_id") val disputeRefundTransactionId: String? = null,
    @SerializedName("dispute_refund_method") val disputeRefundMethod: String? = null,
    @SerializedName("dispute_external_refund_id") val disputeExternalRefundId: String? = null,
    @SerializedName("dispute_refund_status") val disputeRefundStatus: String? = null,
    @SerializedName("dispute_refunded_at") val disputeRefundedAt: String? = null
)

// Only an open, authoritative selection status may collect choices.
val SettlementSelectionStatus.canSubmitChoice: Boolean
    get() = currentRound in 1..3 && !settlementCompleted && !inArbitration && !matched && !currentUserSubmitted
