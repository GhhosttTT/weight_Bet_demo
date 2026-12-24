package com.weightloss.betting.data.remote

import com.google.gson.JsonObject
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import com.weightloss.betting.data.model.CheckIn

internal fun exactCheckInReceipt(code: Int, body: JsonObject?, owner: String, plan: String, day: String?): Boolean {
    fun field(name: String): String? = body?.get(name)?.let {
        if (it.isJsonPrimitive && it.asJsonPrimitive.isString) it.asString else null
    }
    return code == 201 && !field("id").isNullOrBlank() &&
        field("user_id") == owner && field("plan_id") == plan &&
        day != null && field("check_in_date") == day
}

internal fun exactOfflineReceipt(code: Int, body: JsonObject?, row: OfflineCheckInEntity): Boolean =
    exactCheckInReceipt(code, body, row.userId, row.planId, row.checkInDay)

data class OfflineReceipt(val status: Int, val body: JsonObject?, val checkIn: CheckIn?)
