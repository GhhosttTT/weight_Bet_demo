package com.weightloss.betting.data.local

import android.content.Context
import android.os.SystemClock
import com.weightloss.betting.data.model.RecommendationResponse
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class RecommendationCacheManager @Inject constructor(
    @ApplicationContext context: Context
) {
    private val cache = SessionCache<RecommendationResponse>(SystemClock::elapsedRealtime)

    init {
        // Delete the previous device-wide cache; its owner cannot be verified.
        context.getSharedPreferences("recommendation_cache", Context.MODE_PRIVATE)
            .edit().remove("cached_recommendation").apply()
    }

    internal fun put(session: String, recommendation: RecommendationResponse) =
        cache.put(session, recommendation)

    internal fun get(session: String): RecommendationResponse? = cache.get(session)
}

internal class SessionCache<T>(private val now: () -> Long) {
    private data class Entry<T>(val session: String, val data: T, val storedAt: Long)

    @Volatile private var entry: Entry<T>? = null

    fun put(session: String, data: T) {
        entry = Entry(session, data, now())
    }

    fun get(session: String): T? =
        entry?.takeIf { it.session == session && now() - it.storedAt in 0L until 3_600_000L }?.data
}
