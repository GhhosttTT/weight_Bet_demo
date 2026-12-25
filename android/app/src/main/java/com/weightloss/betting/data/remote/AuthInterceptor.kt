package com.weightloss.betting.data.remote

import android.util.Log
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.Interceptor
import okhttp3.Request
import okhttp3.Response
import java.util.Locale
import javax.inject.Inject
import javax.inject.Provider

/**
 * 认证拦截器 - 自动添加 JWT 令牌到请求头，并在 401 时自动刷新令牌
 */
class AuthInterceptor @Inject constructor(
    private val tokenManager: TokenManager,
    private val authRepositoryProvider: Provider<com.weightloss.betting.data.repository.AuthRepository>
) : Interceptor {
    
    companion object {
        private const val TAG = "AuthInterceptor"
    }

    override fun intercept(chain: Interceptor.Chain): Response {
        val original = chain.request()
        val language = Locale.getDefault().toLanguageTag()
        if (isPublicAuthPath(original.url.encodedPath)) {
            return chain.proceed(original.newBuilder().header("Accept-Language", language).build())
        }

        val bound = original.tag(OnlineRequestBinding::class.java) ?: OnlineRequestBinding(
            runBlocking { tokenManager.onlineSession()?.identity }
        )
        val expected = bound.identity
        if (expected == null) {
            // Anonymous requests never acquire a later login through retry.
            return chain.proceed(original.newBuilder().removeHeader("Authorization").build())
        }

        fun current(): OnlineSessionSnapshot = runBlocking { tokenManager.onlineSession() }
            ?.takeIf { it.identity == expected } ?: throw java.io.IOException("登录会话已变更")
        var session = current()
        if (JwtTokenUtils.isExpiringSoon(session.accessToken)) {
            runBlocking { authRepositoryProvider.get().refreshFor(session) }
            session = current()
        }
        fun authenticated(snapshot: OnlineSessionSnapshot): Request =
            original.newBuilder().header("Authorization", "Bearer " + snapshot.accessToken)
                .header("Accept-Language", language).build()
        var response = chain.proceed(authenticated(session))
        try {
            val after = current()
            if (response.code == 401 && original.body?.isOneShot() != true) {
                val refreshed = after.accessToken != session.accessToken ||
                    runBlocking { authRepositoryProvider.get().refreshFor(session) }
                if (refreshed) {
                    val retry = current()
                    response.close()
                    response = chain.proceed(authenticated(retry))
                    current()
                } else {
                    // If refresh ended this session, do not deliver an old response.
                    current()
                }
            }
            return response
        } catch (e: java.io.IOException) {
            response.close()
            throw e
        }
    }
}
