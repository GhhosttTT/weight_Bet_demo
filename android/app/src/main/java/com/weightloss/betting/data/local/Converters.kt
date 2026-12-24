package com.weightloss.betting.data.local

import androidx.room.TypeConverter
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.text.SimpleDateFormat

/**
 * Room 类型转换器
 */
class Converters {
    
    @TypeConverter
    fun fromTimestamp(value: Long?): Date? {
        return value?.let { Date(it) }
    }
    
    @TypeConverter
    fun dateToTimestamp(date: Date?): Long? {
        return date?.time
    }
}

// Capture the device calendar label at the moment of the action, never at replay.
fun checkInDayAt(capturedAt: Date, timeZone: TimeZone = TimeZone.getDefault()): String =
    SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).apply { this.timeZone = timeZone }.format(capturedAt)
