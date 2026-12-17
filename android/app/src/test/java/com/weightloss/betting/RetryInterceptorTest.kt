package com.weightloss.betting

import com.weightloss.betting.data.remote.RetryInterceptor
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Test
import java.net.SocketTimeoutException

class RetryInterceptorTest {
    private fun checkAttempts(request: Request, expected: Int, timeoutFirst: Boolean) {
        var attempts = 0
        val client = OkHttpClient.Builder()
            .addInterceptor(RetryInterceptor())
            .addInterceptor { chain ->
                attempts++
                if (timeoutFirst && attempts == 1) throw SocketTimeoutException()
                Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1)
                    .code(503).message("Unavailable").body("last".toResponseBody()).build()
            }.build()
        client.newCall(request).execute().use {
            assertEquals(503, it.code)
            assertEquals("last", it.body!!.string())
        }
        assertEquals(expected, attempts)
    }

    @Test fun postIsNotReplayed() {
        checkAttempts(Request.Builder().url("https://example.invalid/check-ins")
            .post("{}".toRequestBody()).build(), 1, false)
    }

    @Test fun timeoutDoesNotMaskFinalReadableServerResponse() {
        checkAttempts(Request.Builder().url("https://example.invalid/history").build(), 3, true)
    }
}
