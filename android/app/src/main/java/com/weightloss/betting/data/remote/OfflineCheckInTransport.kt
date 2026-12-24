package com.weightloss.betting.data.remote

import android.content.Context
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
import com.weightloss.betting.data.model.CheckIn
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.HttpUrl.Companion.toHttpUrl
import okio.BufferedSink
import java.io.IOException
import java.util.Locale
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class OfflineCheckInTransport @Inject constructor(
    @ApplicationContext context: Context,
    private val gson: Gson,
    private val tokenManager: TokenManager
) {
    private val url = context.getString(com.weightloss.betting.R.string.api_base_url)
        .toHttpUrl().newBuilder().addPathSegments("api/check-ins").build()
    // Same configured endpoint and default platform TLS policy as NetworkModule; no shared
    // auth/retry chain. A tagged network guard and one-shot body forbid follow-up exchanges.
    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .retryOnConnectionFailure(false).followRedirects(false).followSslRedirects(false)
        .addNetworkInterceptor { chain ->
            val once = chain.request().tag(AtomicBoolean::class.java)
                ?: throw IOException("Offline request missing attempt")
            if (!once.compareAndSet(false, true)) throw IOException("Offline request already attempted")
            chain.proceed(chain.request())
        }.build()

    suspend fun upload(identity: OnlineSessionIdentity, row: OfflineCheckInEntity): OfflineReceipt =
        withContext(Dispatchers.IO) {
            val session = tokenManager.onlineSession()?.takeIf { it.identity == identity }
                ?: throw IOException("Session changed")
            val day = row.checkInDay ?: throw IOException("Unknown local day")
            if (row.userId != identity.owner) throw IOException("Session changed")
            val json = JsonObject().apply {
                addProperty("plan_id", row.planId); addProperty("weight", row.weight)
                addProperty("check_in_date", day)
                row.note?.let { addProperty("note", it) }
                // Existing Android offline payload never uploads a photo URL.
            }
            val delegate = gson.toJson(json).toRequestBody("application/json".toMediaType())
            val body = object : RequestBody() {
                override fun contentType() = delegate.contentType()
                override fun contentLength() = delegate.contentLength()
                override fun isOneShot() = true
                override fun writeTo(sink: BufferedSink) = delegate.writeTo(sink)
            }
            val request = Request.Builder().url(url).post(body)
                .tag(AtomicBoolean::class.java, AtomicBoolean())
                .header("Authorization", "Bearer " + session.accessToken)
                .header("Accept-Language", Locale.getDefault().toLanguageTag()).build()
            if (!tokenManager.isCurrent(identity)) throw IOException("Session changed")
            client.newCall(request).execute().use { response ->
                val raw = if (response.code == 201) runCatching {
                    gson.fromJson(response.body?.string(), JsonObject::class.java)
                }.getOrNull() else null
                val confirmed = if (exactOfflineReceipt(response.code, raw, row)) runCatching {
                    gson.fromJson(raw, CheckIn::class.java)
                }.getOrNull() else null
                OfflineReceipt(response.code, raw, confirmed)
            }
        }
}
