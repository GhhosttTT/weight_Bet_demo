package com.weightloss.betting.data.remote

import com.weightloss.betting.data.model.*
import okhttp3.MultipartBody
import retrofit2.Response
import retrofit2.http.*

/**
 * API 服务接口定义
 */
interface ApiService {

    @GET("api/config/locale")
    suspend fun getLocale(): Response<LocaleConfig>
    
    // ==================== 认证 API ====================
    
    @POST("api/auth/register")
    suspend fun register(@Body request: RegisterRequest): Response<AuthResult>
    
    @POST("api/auth/login")
    suspend fun login(@Body request: LoginRequest): Response<AuthResult>
    
    @GET("api/me/pending-actions")
    suspend fun getPendingActions(): Response<PendingActionsResponse>
    
    @POST("api/auth/refresh")
    suspend fun refreshToken(@Body request: RefreshTokenRequest): Response<AuthResult>

    @POST("api/auth/logout")
    suspend fun logout(@Body request: RefreshTokenRequest): Response<Map<String, String>>

    @POST("api/auth/handoff/redeem")
    suspend fun redeemHandoff(@Body request: HandoffRedeemRequest): Response<AuthResult>
    
    @POST("api/auth/google")
    suspend fun googleLogin(@Body request: GoogleLoginRequest): Response<AuthResult>

    @POST("api/growth/public-events")
    suspend fun recordPublicGrowthEvent(@Body request: Map<String, String>): Response<Map<String, String>>
    
    // ==================== 用户 API ====================
    
    @GET("api/users/{userId}")
    suspend fun getUserProfile(@Path("userId") userId: String): Response<User>
    
    @PUT("api/users/{userId}")
    suspend fun updateUserProfile(
        @Path("userId") userId: String,
        @Body request: UpdateUserRequest
    ): Response<User>

    @DELETE("api/users/{userId}")
    suspend fun deleteUserAccount(@Path("userId") userId: String): Response<Map<String, String>>

    @POST("api/users/{userId}/payment-methods")
    suspend fun bindPaymentMethod(
        @Path("userId") userId: String,
        @Body request: BindPaymentMethodRequest
    ): Response<User>
    
    @GET("api/payments/users/{userId}/balance")
    suspend fun getBalance(@Path("userId") userId: String): Response<Balance>
    
    @GET("api/payments/users/{userId}/transactions")
    suspend fun getTransactions(
        @Path("userId") userId: String,
        @Query("offset") offset: Int = 0,
        @Query("limit") limit: Int = 20
    ): Response<List<Transaction>>

    @GET("api/payments/transactions/{transactionId}")
    suspend fun getTransactionStatus(
        @Path("transactionId") transactionId: String
    ): Response<TransactionStatusResult>

    @GET("api/payments/transactions/{transactionId}/resume")
    suspend fun resumeChargeIntent(
        @Path("transactionId") transactionId: String
    ): Response<ChargeIntentResult>
    
    // ==================== 对赌计划 API ====================
    
    @POST("api/betting-plans")
    suspend fun createPlan(@Body request: CreatePlanRequest): Response<BettingPlan>
    
    @GET("api/betting-plans/{planId}")
    suspend fun getPlanDetails(@Path("planId") planId: String): Response<BettingPlan>
    
    @GET("api/betting-plans/users/{userId}/plans")
    suspend fun getUserPlans(
        @Path("userId") userId: String,
        @Query("status") status: String? = null
    ): Response<List<BettingPlan>>
    
    @GET("api/betting-plans/users/{userId}/statistics")
    suspend fun getUserStatistics(@Path("userId") userId: String): Response<UserStatistics>
    
    @POST("api/betting-plans/{planId}/accept")
    suspend fun acceptPlan(
        @Path("planId") planId: String,
        @Body request: AcceptPlanRequest
    ): Response<BettingPlan>
    
    @POST("api/betting-plans/{planId}/reject")
    suspend fun rejectPlan(@Path("planId") planId: String, @Query("expected_status") expected: String,
                           @Tag binding: PlanDecisionBinding): Response<Unit>
    
    @POST("api/betting-plans/{planId}/cancel")
    suspend fun cancelPlan(@Path("planId") planId: String, @Query("expected_status") expected: String,
                           @Tag binding: PlanDecisionBinding): Response<Unit>

    @GET("api/betting-plans/me/progress")
    suspend fun planProgress(@Query("plan") planId: String, @Tag binding: PlanDecisionBinding): Response<PlanProgressResponse>
    
    @POST("api/betting-plans/{planId}/revoke")
    suspend fun revokePlan(@Path("planId") planId: String, @Tag binding: PlanDecisionBinding): Response<Unit>
    
    @POST("api/betting-plans/{planId}/confirm")
    suspend fun confirmPlan(@Path("planId") planId: String, @Tag binding: PlanDecisionBinding): Response<BettingPlan>

    @POST("api/growth/plans/{planId}/result-share")
    suspend fun createResultShare(
        @Path("planId") planId: String,
        @Body request: ResultShareRequest
    ): Response<ResultShareResponse>

    @POST("api/growth/plans/{planId}/result-share/revoke")
    suspend fun revokeResultShare(@Path("planId") planId: String): Response<Unit>

    @POST("api/growth/result-shares/{token}/share-clicked")
    suspend fun recordResultShareClick(
        @Path("token") token: String,
        @Body request: Map<String, String>
    ): Response<Unit>
    
    // ==================== 打卡 API ====================
    
    @POST("api/check-ins")
    suspend fun createCheckIn(@Body request: CreateCheckInRequest): Response<com.google.gson.JsonObject>

    @Multipart
    @POST("api/check-ins/{checkInId}/photo/upload")
    suspend fun uploadCheckInPhoto(
        @Path("checkInId") checkInId: String,
        @Part photo: MultipartBody.Part
    ): Response<CheckIn>
    
    @GET("api/check-ins/plan/{planId}/user/{userId}")
    suspend fun getCheckInHistory(
        @Path("planId") planId: String,
        @Path("userId") userId: String
    ): Response<List<CheckIn>>
    
    @GET("api/check-ins/plan/{planId}/progress")
    suspend fun getProgress(
        @Path("planId") planId: String
    ): Response<ProgressStats>

    // ==================== 结算选择 API ====================

    @POST("api/settlement-choices/{planId}")
    suspend fun submitSettlementChoice(
        @Path("planId") planId: String,
        @Body request: SettlementChoiceRequest
    ): Response<SettlementChoiceResponse>

    @GET("api/settlement-choices/{planId}/status")
    suspend fun getSettlementStatus(
        @Path("planId") planId: String
    ): Response<SettlementSelectionStatus>

    @POST("api/settlements/{settlementId}/dispute")
    suspend fun submitDispute(
        @Path("settlementId") settlementId: String,
        @Body request: DisputeCreateRequest
    ): Response<DisputeResponse>
    
    // ==================== 支付 API ====================
    
    @POST("api/payments/charge/intent")
    suspend fun createChargeIntent(@Body request: ChargeIntentRequest): Response<ChargeIntentResult>

    @POST("api/payments/setup-intent")
    suspend fun createSetupIntent(): Response<SetupIntentResult>
    
    @POST("api/payments/withdraw")
    suspend fun withdraw(@Body request: WithdrawRequest): Response<WithdrawResult>

    @POST("api/payments/connect/onboarding")
    suspend fun createConnectOnboardingLink(): Response<ConnectOnboardingResult>
    
    // ==================== 社交 API ====================
    
    @GET("api/social/leaderboard/{type}")
    suspend fun getLeaderboard(
        @Path("type") type: String,
        @Query("limit") limit: Int = 100
    ): Response<List<LeaderboardEntry>>
    
    @POST("api/social/plans/{planId}/comments")
    suspend fun postComment(
        @Path("planId") planId: String,
        @Body request: CommentRequest
    ): Response<Comment>
    
    @GET("api/social/plans/{planId}/comments")
    suspend fun getComments(@Path("planId") planId: String): Response<List<Comment>>
    
    @GET("api/social/users/{userId}/badges")
    suspend fun getUserBadges(@Path("userId") userId: String): Response<List<Badge>>
    
    // ==================== 通知 API ====================
    
    @POST("api/notifications/register")
    suspend fun registerDeviceToken(@Body request: Map<String, String>): Response<Unit>
    
    // ==================== 邀请相关 API ====================
    
    @GET("api/users/search")
    suspend fun searchFriend(@Query("email") email: String): Response<UserSearchResult>
    
    @POST("api/betting-plans/{planId}/invite")
    suspend fun inviteFriend(
        @Path("planId") planId: String,
        @Body request: InviteFriendRequest
    ): Response<Invitation>
    
    @GET("api/invitations")
    suspend fun getInvitations(@Query("status") status: String? = null): Response<List<Invitation>>
    
    @GET("api/invitations/{invitationId}")
    suspend fun getInvitationDetails(@Path("invitationId") invitationId: String): Response<Invitation>
    
    @POST("api/invitations/{invitationId}/view")
    suspend fun markInvitationViewed(@Path("invitationId") invitationId: String): Response<Invitation>
    
    @POST("api/betting-plans/{planId}/abandon")
    suspend fun abandonPlan(
        @Path("planId") planId: String,
        @Body request: AbandonPlanRequest,
        @Tag binding: PlanDecisionBinding
    ): Response<AbandonPlanResult>
    
    // ==================== 推荐 API ====================
    
    @GET("api/recommendations/")
    suspend fun getRecommendation(
        @Query("use_cache") useCache: Boolean = true
    ): Response<RecommendationResponse>
    
    @POST("api/recommendations/refresh")
    suspend fun refreshRecommendation(): Response<RecommendationResponse>
}
