package com.weightloss.betting.data.local.dao

import androidx.room.*
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import kotlinx.coroutines.flow.Flow
import java.util.Date

@Dao
interface OfflineCheckInDao {
    @Query("SELECT * FROM offline_check_ins WHERE userId = :owner AND checkInDay IS NOT NULL AND syncStatus = 'pending' AND syncAttempts = 0 ORDER BY createdAt ASC, localId ASC")
    suspend fun getPendingCheckIns(owner: String): List<OfflineCheckInEntity>

    @Query("SELECT COUNT(*) FROM offline_check_ins WHERE userId = :owner AND syncStatus != 'synced'")
    fun observePendingCount(owner: String): Flow<Int>

    @Insert(onConflict = OnConflictStrategy.ABORT)
    suspend fun insertOfflineCheckIn(checkIn: OfflineCheckInEntity): Long

    // The persisted payload and attempt must still be the exact event selected for upload.
    @Query("UPDATE offline_check_ins SET syncStatus = :newStatus, syncAttempts = :newAttempts, lastSyncAttempt = :attemptAt, errorMessage = :error WHERE localId = :id AND userId = :owner AND planId = :plan AND checkInDay = :day AND weight = :weight AND checkInDate = :recordedAt AND createdAt = :createdAt AND note IS :note AND photoUrl IS :photo AND syncStatus = :oldStatus AND syncAttempts = :oldAttempts AND lastSyncAttempt IS :oldAttemptAt")
    suspend fun transition(id: Long, owner: String, plan: String, day: String, weight: Double,
        recordedAt: Date, createdAt: Date, note: String?, photo: String?, oldStatus: String,
        oldAttempts: Int, oldAttemptAt: Date?, newStatus: String, newAttempts: Int,
        attemptAt: Date, error: String?): Int

    @Query("DELETE FROM offline_check_ins WHERE localId = :id AND userId = :owner AND planId = :plan AND checkInDay = :day AND weight = :weight AND checkInDate = :recordedAt AND createdAt = :createdAt AND note IS :note AND photoUrl IS :photo AND syncStatus = 'synced' AND syncAttempts = 1 AND lastSyncAttempt = :attemptAt")
    suspend fun deleteConfirmed(id: Long, owner: String, plan: String, day: String,
        weight: Double, recordedAt: Date, createdAt: Date, note: String?, photo: String?, attemptAt: Date): Int

    @Query("SELECT * FROM offline_check_ins WHERE userId = :owner ORDER BY createdAt DESC, localId DESC")
    fun getOfflineCheckInsByUser(owner: String): Flow<List<OfflineCheckInEntity>>
}
