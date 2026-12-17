package com.weightloss.betting

import com.weightloss.betting.data.local.SessionCache
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SessionCacheTest {
    @Test fun otherSessionsCannotReadEvenBeforeExpiry() {
        val cache = SessionCache<String> { 100L }
        cache.put("session-one", "private advice")
        assertEquals("private advice", cache.get("session-one"))
        assertNull(cache.get("session-two"))
    }

    @Test fun expiresAtOneHour() {
        var time = 100L
        val cache = SessionCache<String> { time }
        cache.put("session", "old advice")
        time += 3_600_000L
        assertNull(cache.get("session"))
    }
}
