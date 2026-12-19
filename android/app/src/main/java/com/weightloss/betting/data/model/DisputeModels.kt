package com.weightloss.betting.data.model

import com.google.gson.annotations.SerializedName

data class DisputeCreateRequest(
    val reason: String,
    val description: String? = null
)

data class DisputeResponse(
    val id: String,
    @SerializedName("settlement_id") val settlementId: String,
    val status: String,
    @SerializedName("admin_notes") val adminNotes: String? = null,
    @SerializedName("refund_amount") val refundAmount: Double? = null,
    @SerializedName("refund_transaction_id") val refundTransactionId: String? = null,
    @SerializedName("refund_method") val refundMethod: String? = null,
    @SerializedName("external_refund_id") val externalRefundId: String? = null,
    @SerializedName("refund_status") val refundStatus: String? = null,
    @SerializedName("refunded_at") val refundedAt: String? = null
)
