package com.weightloss.betting.data.local

import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import com.weightloss.betting.data.remote.OnlineSessionIdentity
import java.util.Date

data class OfflineHistoryRow(val localId: Long, val planId: String, val day: String?,
    val recordedAt: Date, val weight: Double, val status: String, val awaiting: Boolean)
data class OfflineHistorySnapshot(val identity: OnlineSessionIdentity?, val rows: List<OfflineHistoryRow>)
internal data class ActiveOfflineEvent(val identity: OnlineSessionIdentity, val localId: Long)

internal fun offlineHistoryRow(row: OfflineCheckInEntity, identity: OnlineSessionIdentity,
    active: ActiveOfflineEvent?): OfflineHistoryRow? {
    if (identity.owner.isBlank() || row.userId != identity.owner) return null
    if (row.syncStatus == "synced" && row.checkInDay != null) return null
    val awaiting = row.syncStatus != "synced"
    val text = when {
        row.checkInDay == null && !awaiting -> "原打卡日未知·旧本机记录（同步状态未核实）"
        row.checkInDay == null -> "原打卡日未知·待确认"
        row.syncStatus == "syncing" && active == ActiveOfflineEvent(identity, row.localId) -> "上传中"
        row.syncStatus == "pending" && row.syncAttempts == 0 -> "本机已保存·待同步"
        else -> "同步结果待确认"
    }
    return OfflineHistoryRow(row.localId,row.planId,row.checkInDay,row.checkInDate,row.weight,text,awaiting)
}
