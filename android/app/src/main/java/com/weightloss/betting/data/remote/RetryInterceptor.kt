package com.weightloss.betting.data.remote

import okhttp3.Interceptor
import okhttp3.Response
import java.io.IOException
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import kotlinx.coroutines.runBlocking

/**
 * 请求重试拦截器 - 自动重试失败的网络请求
 */
class RetryInterceptor @Inject constructor(private val tokenManager: TokenManager) : Interceptor {
    
    companion object {
        private const val MAX_RETRY_COUNT = 3
        private const val INITIAL_BACKOFF_MS = 1000L
    }
    
    override fun intercept(chain: Interceptor.Chain): Response {
        val original = chain.request()
        // Plan decisions are bound at the confirmation screen. Never rebind them
        // to a later login or let an ambiguous write run a second time.
        val decision = original.tag(com.weightloss.betting.data.model.PlanDecisionBinding::class.java)
        if (decision != null) {
            val bound = original.newBuilder().tag(OnlineRequestBinding::class.java,
                OnlineRequestBinding(OnlineSessionIdentity(decision.owner, decision.generation)))
            val body = original.body ?: return chain.proceed(bound.build())
            val once = object : okhttp3.RequestBody() {
                override fun contentType() = body.contentType()
                override fun contentLength() = body.contentLength()
                override fun writeTo(sink: okio.BufferedSink) = body.writeTo(sink)
                override fun isOneShot() = true
            }
            return chain.proceed(bound.method(original.method, once).build())
        }
        val request = if (isPublicAuthPath(original.url.encodedPath)) original else
            original.newBuilder().tag(OnlineRequestBinding::class.java,
                OnlineRequestBinding(runBlocking { tokenManager.onlineSession()?.identity })).build()
        if (com.weightloss.betting.BuildConfig.BUILD_TYPE == "preview") {
            // A sleeping Render instance can take longer than a normal read timeout.
            // Never replay a mutation while the preview is waking up.
            return chain.withReadTimeout(110, TimeUnit.SECONDS).proceed(request)
        }
        // Inference can take 90 seconds. Avoid queuing duplicate model requests.
        if (request.url.encodedPath.startsWith("/api/recommendations/")) {
            return chain.withReadTimeout(100, TimeUnit.SECONDS).proceed(request)
        }
        // Never replay a settlement choice after an ambiguous failure.
        if (request.method.equals("POST", ignoreCase = true) &&
            Regex("^/api/settlement-choices/[^/]+$").matches(request.url.encodedPath)) {
            return chain.proceed(request)
        }
        var response: Response? = null
        var exception: IOException? = null
        var tryCount = 0
        
        while (tryCount < MAX_RETRY_COUNT) {
            try {
                response = chain.proceed(request)
                
                // 如果响应成功或者是客户端错误(4xx),不重试
                if (response.isSuccessful || response.code in 400..499) {
                    return response
                }
                
                // 服务器错误(5xx),关闭响应并准备重试
                response.close()
                
            } catch (e: IOException) {
                exception = e
                
                // 如果不是超时错误,不重试
                if (e !is SocketTimeoutException) {
                    throw e
                }
            }
            
            tryCount++
            
            // 如果还有重试次数,等待后重试
            if (tryCount < MAX_RETRY_COUNT) {
                val backoffTime = INITIAL_BACKOFF_MS * tryCount
                Thread.sleep(backoffTime)
            }
        }
        
        // 如果所有重试都失败,抛出异常或返回最后的响应
        exception?.let { throw it }
        return response ?: throw IOException("请求失败且无响应")
    }
}
