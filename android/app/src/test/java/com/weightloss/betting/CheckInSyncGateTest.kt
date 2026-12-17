package com.weightloss.betting

import com.weightloss.betting.data.local.CheckInSyncGate
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

class CheckInSyncGateTest {
    @Test fun overlappingSyncReadsQueueOnlyAfterPreviousWrite() = runBlocking {
        val gate = CheckInSyncGate()
        val resume = CompletableDeferred<Unit>()
        val events = mutableListOf<String>()
        val first = launch(start = CoroutineStart.UNDISPATCHED) {
            gate.run {
                events.add("read")
                resume.await()
                events.add("write")
            }
        }
        val second = launch(start = CoroutineStart.UNDISPATCHED) {
            gate.run { events.add("reread") }
        }
        assertEquals(listOf("read"), events)
        resume.complete(Unit)
        first.join()
        second.join()
        assertEquals(listOf("read", "write", "reread"), events)
    }
}
