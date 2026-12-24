package com.weightloss.betting.di

import com.weightloss.betting.data.remote.ApiService
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.repository.*
import com.weightloss.betting.data.local.CacheManager
import com.weightloss.betting.data.local.OfflineSyncService
import com.weightloss.betting.data.local.RecommendationCacheManager
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import javax.inject.Singleton

/**
 * Repository 模块 - 提供 Repository 依赖
 */
@Module
@InstallIn(SingletonComponent::class)
object RepositoryModule {
    
    @Provides
    @Singleton
    fun provideAuthRepository(
        apiService: ApiService,
        tokenManager: TokenManager
    ): AuthRepository {
        return AuthRepository(apiService, tokenManager)
    }
    
    @Provides
    @Singleton
    fun provideUserRepository(
        apiService: ApiService,
        cacheManager: CacheManager,
        tokenManager: TokenManager
    ): UserRepository {
        return UserRepository(apiService, cacheManager, tokenManager)
    }
    
    @Provides
    @Singleton
    fun provideBettingPlanRepository(
        apiService: ApiService,
        cacheManager: CacheManager
    ): BettingPlanRepository {
        return BettingPlanRepository(apiService, cacheManager)
    }
    
    @Provides
    @Singleton
    fun provideCheckInRepository(
        apiService: ApiService,
        cacheManager: CacheManager,
        offlineSyncService: OfflineSyncService,
        tokenManager: com.weightloss.betting.data.remote.TokenManager,
        gson: com.google.gson.Gson
    ): CheckInRepository {
        return CheckInRepository(apiService, cacheManager, offlineSyncService, tokenManager, gson)
    }
    
    @Provides
    @Singleton
    fun providePaymentRepository(
        apiService: ApiService
    ): PaymentRepository {
        return PaymentRepository(apiService)
    }
    
    @Provides
    @Singleton
    fun provideSocialRepository(
        apiService: ApiService
    ): SocialRepository {
        return SocialRepository(apiService)
    }
    
    @Provides
    @Singleton
    fun provideRecommendationRepository(
        apiService: ApiService,
        cacheManager: RecommendationCacheManager
    ): RecommendationRepository {
        return RecommendationRepository(apiService, cacheManager)
    }
}
