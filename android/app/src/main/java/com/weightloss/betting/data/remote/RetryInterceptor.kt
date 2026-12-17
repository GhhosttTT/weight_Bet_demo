package com.weightloss.betting.data.remote

import okhttp3.Interceptor
import okhttp3.Response
import java.io.IOException
import java.net.SocketTimeoutException
import javax.inject.Inject

/**
 * 请求重试拦截器 - 自动重试失败的网络请求
 */
class RetryInterceptor @Inject constructor() : Interceptor {
    
    companion object {
        private const val MAX_RETRY_COUNT = 3
        private const val INITIAL_BACKOFF_MS = 1000L
    }
    
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        // 超时并不代表服务器未处理请求；不自动重放打卡等写入。
        if (request.method != "GET" && request.method != "HEAD") {
            return chain.proceed(request)
        }

        var attempt = 1
        while (true) {
            if (chain.call().isCanceled()) throw IOException("Canceled")
            try {
                val response = chain.proceed(request)
                // 仅关闭将被替换的响应，最终响应由调用方读取和关闭。
                if (response.code !in 500..599 || attempt >= MAX_RETRY_COUNT) {
                    return response
                }
                response.close()
            } catch (timeout: SocketTimeoutException) {
                if (attempt >= MAX_RETRY_COUNT || chain.call().isCanceled()) throw timeout
            }

            try {
                Thread.sleep(INITIAL_BACKOFF_MS * attempt)
            } catch (interrupted: InterruptedException) {
                Thread.currentThread().interrupt()
                throw IOException("Retry interrupted", interrupted)
            }
            attempt++
        }
    }
}
