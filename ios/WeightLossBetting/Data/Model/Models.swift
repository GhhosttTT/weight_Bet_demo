import Foundation

// MARK: - User Model

public struct User: Codable {
    let id: String
    let email: String? // 兼容后端无 email 字段
    let nickname: String
    let gender: Gender
    let age: Int
    let height: Double // cm
    let currentWeight: Double // kg
    let targetWeight: Double? // kg
    let paymentMethod: String?
    let createdAt: Date
    let updatedAt: Date
    
    enum CodingKeys: String, CodingKey {
        case id, email, nickname, gender, age, height
        case currentWeight = "current_weight"
        case targetWeight = "target_weight"
        case paymentMethod = "payment_method_id"
        case createdAt = "created_at"
        case updatedAt = "updated_at"
    }
}

public enum Gender: String, Codable {
    case male
    case female
}

struct DemoChargeResponse: Codable {
    let success: Bool
    let message: String
    let amount: Double
    let newBalance: Double

    enum CodingKeys: String, CodingKey {
        case success, message, amount
        case newBalance = "newBalance"
    }
}

// MARK: - Betting Plan Model

struct BettingPlan: Codable {
    let id: String
    let creatorId: String
    let creatorNickname: String?
    let creatorEmail: String?
    let participantId: String?
    let participantNickname: String?
    let participantEmail: String?
    let status: PlanStatus
    let betAmount: Double
    let startDate: Date
    let endDate: Date
    let description: String?
    let creatorInitialWeight: Double
    let creatorTargetWeight: Double
    let creatorTargetWeightLoss: Double
    let participantInitialWeight: Double?
    let participantTargetWeight: Double?
    let participantTargetWeightLoss: Double?
    let creatorAchieved: Bool? = nil
    let participantAchieved: Bool? = nil
    let createdAt: Date
    let activatedAt: Date?
    let abandonedBy: String?
    let abandonedAt: Date?
    let expiryCheckedAt: Date?
    
    // Computed properties to check role
    var isCreator: Bool {
        guard let currentUserId = AuthRepository.shared.getCurrentUserId() else { return false }
        return creatorId == currentUserId
    }
    
    var isParticipant: Bool {
        guard let currentUserId = AuthRepository.shared.getCurrentUserId() else { return false }
        return participantId == currentUserId
    }
    
    enum CodingKeys: String, CodingKey {
        case id, status, description
        case creatorId = "creator_id"
        case creatorNickname = "creator_nickname"
        case creatorEmail = "creator_email"
        case participantId = "participant_id"
        case participantNickname = "participant_nickname"
        case participantEmail = "participant_email"
        case betAmount = "bet_amount"
        case startDate = "start_date"
        case endDate = "end_date"
        case creatorInitialWeight = "creator_initial_weight"
        case creatorTargetWeight = "creator_target_weight"
        case creatorTargetWeightLoss = "creator_target_weight_loss"
        case participantInitialWeight = "participant_initial_weight"
        case participantTargetWeight = "participant_target_weight"
        case participantTargetWeightLoss = "participant_target_weight_loss"
        case creatorAchieved = "creator_achieved"
        case participantAchieved = "participant_achieved"
        case createdAt = "created_at"
        case activatedAt = "activated_at"
        case abandonedBy = "abandoned_by"
        case abandonedAt = "abandoned_at"
        case expiryCheckedAt = "expiry_checked_at"
    }
}

enum PlanStatus: String, Codable {
    case pending              // 待接受
    case pendingConfirmation = "waiting_double_check"  // 待二次确认（被邀请人已接受，等待发起人确认）
    case active               // 进行中
    case completed            // 已完成
    case cancelled            // 已取消
    case rejected             // 已拒绝
    case expired              // 已过期
}

enum PlanDecision {
    case confirm, cancel, exit, decline, revoke, abandon

    var path: String {
        switch self {
        case .confirm: return "confirm"
        case .cancel: return "cancel?expected_status=waiting_double_check"
        case .exit: return "reject?expected_status=waiting_double_check"
        case .decline: return "reject?expected_status=pending"
        case .revoke: return "revoke"
        case .abandon: return "abandon"
        }
    }

    var body: Data {
        self == .abandon ? Data(#"{"confirmation":true,"expected_status":"active"}"#.utf8) : Data("{}".utf8)
    }

    func allows(_ plan: BettingPlan, owner: String) -> Bool {
        guard !owner.isEmpty else { return false }
        let creator = owner == plan.creatorId
        switch self {
        case .revoke: return creator && plan.status == .pending && plan.participantId == nil
        case .decline: return !creator && plan.status == .pending && plan.participantId == nil
        case .confirm, .cancel: return creator && plan.status == .pendingConfirmation && plan.participantId != nil
        case .exit: return owner == plan.participantId && plan.status == .pendingConfirmation
        case .abandon: return plan.status == .active && (creator || owner == plan.participantId)
        }
    }

    var success: String {
        switch self {
        case .confirm: return "计划已生效"
        case .revoke: return "计划已撤销"
        case .cancel: return "计划已取消，双方金额已解冻"
        case .decline: return "已拒绝邀请"
        case .exit: return "已退出等待，双方金额已解冻"
        case .abandon: return "已放弃进行中的计划"
        }
    }
}

struct PlanProgressResponse: Decodable {
    struct Receipt: Decodable {
        let id: String
        let status: PlanStatus
        let funds: String
    }
    let plans: [Receipt]

    static func feedback(code: Int?, planId: String, progress: Self?) -> String {
        if code == 401 { return "登录已失效，请重新登录后核对计划。" }
        let rejected = (400..<500).contains(code ?? 0) && code != 408
        let prefix = rejected ? "服务器未接受本次操作。" : "未收到确定结果，请勿重复提交。"
        let fallback = prefix + "请返回计划列表刷新并核对资金明细。"
        guard let plans = progress?.plans, plans.count == 1, plans[0].id == planId else { return fallback }
        switch plans[0].status {
        case .active: return prefix + "计划当前已生效。退出等待不会自动转为放弃。"
        case .pendingConfirmation: return prefix + "仍在等待确认，请重新打开计划核对后再决定。"
        case .cancelled, .rejected:
            return prefix + (plans[0].funds == "released" ? "计划已结束，你的金额已解冻。" : "计划已结束，请核对资金明细。")
        default: return fallback
        }
    }
}

// MARK: - Badge Model

struct Badge: Codable {
    let id: String
    let userId: String
    let badgeType: String
    let badgeName: String
    let badgeDescription: String
    let earnedAt: Date
    
    enum CodingKeys: String, CodingKey {
        case id
        case userId = "user_id"
        case badgeType = "badge_type"
        case badgeName = "badge_name"
        case badgeDescription = "badge_description"
        case earnedAt = "earned_at"
    }
}

// MARK: - Check-In Model

struct CheckIn: Codable {
    let id: String
    let userId: String
    let planId: String
    let weight: Double
    let checkInDate: Date
    let photoUrl: String?
    let note: String?
    let reviewStatus: ReviewStatus
    let reviewerId: String?
    let reviewComment: String?
    let createdAt: Date
    
    enum CodingKeys: String, CodingKey {
        case id, weight, note
        case userId = "user_id"
        case planId = "plan_id"
        case checkInDate = "check_in_date"
        case photoUrl = "photo_url"
        case reviewStatus = "review_status"
        case reviewerId = "reviewer_id"
        case reviewComment = "review_comment"
        case createdAt = "created_at"
    }
}

enum ReviewStatus: String, Codable {
    case pending
    case approved
    case rejected
}

// MARK: - Progress Stats

struct ProgressStats: Codable {
    let currentWeight: Double
    let initialWeight: Double
    let targetWeight: Double
    let weightLoss: Double
    let targetWeightLoss: Double
    let progressPercentage: Double
    let checkInCount: Int
    let daysRemaining: Int
    
    enum CodingKeys: String, CodingKey {
        case checkInCount = "check_in_count"
        case currentWeight = "current_weight"
        case daysRemaining = "days_remaining"
        case initialWeight = "initial_weight"
        case progressPercentage = "progress_percentage"
        case targetWeight = "target_weight"
        case targetWeightLoss = "target_weight_loss"
        case weightLoss = "weight_loss"
    }
}

// MARK: - Balance

struct Balance: Codable {
    let userId: String
    let availableBalance: Double
    let frozenBalance: Double
    let updatedAt: Date
    
    enum CodingKeys: String, CodingKey {
        case userId = "user_id"
        case availableBalance = "available_balance"
        case frozenBalance = "frozen_balance"
        case updatedAt = "updated_at"
    }
}

// MARK: - Bank Account

struct BankAccount: Codable {
    let bankName: String
    let accountNumber: String
    let accountHolderName: String
    
    enum CodingKeys: String, CodingKey {
        case bankName = "bank_name"
        case accountNumber = "account_number"
        case accountHolderName = "account_holder_name"
    }
}

// MARK: - Transaction

struct Transaction: Codable {
    let id: String
    let userId: String
    let type: TransactionType
    let amount: Double
    let status: TransactionStatus
    let relatedPlanId: String?
    let relatedSettlementId: String?
    let createdAt: Date
    let completedAt: Date?
    
    enum CodingKeys: String, CodingKey {
        case id, type, amount, status
        case userId = "user_id"
        case relatedPlanId = "related_plan_id"
        case relatedSettlementId = "related_settlement_id"
        case createdAt = "created_at"
        case completedAt = "completed_at"
    }
}

enum TransactionType: String, Codable {
    case charge
    case freeze
    case unfreeze
    case transfer
    case withdraw
    case refund
}

enum TransactionStatus: String, Codable {
    case pending
    case completed
    case failed
}

// MARK: - Auth Models

struct LoginRequest: Codable {
    let email: String
    let password: String
}

struct RegisterRequest: Codable {
    let email: String
    let password: String
    let nickname: String
    let gender: String
    let age: Int
    let height: Double
    let currentWeight: Double
    let referralCode: String?
    let growthSource: String?
    let growthCampaign: String?
    
    enum CodingKeys: String, CodingKey {
        case email, password, nickname, gender, age, height
        case currentWeight = "current_weight"
        case referralCode = "referral_code"
        case growthSource = "growth_source"
        case growthCampaign = "growth_campaign"
    }
}

struct AuthResponse: Codable {
    let userId: String
    let email: String
    let nickname: String
    let accessToken: String
    let refreshToken: String
    let tokenType: String
    
    enum CodingKeys: String, CodingKey {
        case userId = "user_id"
        case email, nickname
        case accessToken = "access_token"
        case refreshToken = "refresh_token"
        case tokenType = "token_type"
    }
}



// MARK: - API Response Wrapper

struct APIResponse<T: Codable>: Codable {
    let success: Bool
    let data: T?
    let message: String?
    let error: String?
}

// MARK: - Recommendation Models

struct ExerciseRecommendation: Codable {
    let type: String
    let duration: Int
    let intensity: String
    let description: String?
}

struct DietRecommendation: Codable {
    let mealType: String
    let foodItems: [String]
    let calories: Int?
    let tips: String?
    
    enum CodingKeys: String, CodingKey {
        case mealType = "meal_type"
        case foodItems = "food_items"
        case calories, tips
    }
}

struct RecommendationResponse: Codable {
    let success: Bool
    let exerciseRecommendations: [ExerciseRecommendation]
    let dietRecommendations: [DietRecommendation]
    let dailyCaloriesTarget: Int?
    let waterIntakeTarget: Int?
    let sleepTarget: Int?
    let tips: String?
    let generatedAt: Date?
    
    enum CodingKeys: String, CodingKey {
        case success, tips
        case exerciseRecommendations = "exercise_recommendations"
        case dietRecommendations = "diet_recommendations"
        case dailyCaloriesTarget = "daily_calories_target"
        case waterIntakeTarget = "water_intake_target"
        case sleepTarget = "sleep_target"
        case generatedAt = "generated_at"
    }
}

// MARK: - Supporting Models

struct PhotoUploadResponse: Codable {
    let photoUrl: String
    
    enum CodingKeys: String, CodingKey {
        case photoUrl = "photo_url"
    }
}

struct ChargeResult: Codable {
    let success: Bool
    let message: String?
    let amount: Double
    let newBalance: Double?
    
    enum CodingKeys: String, CodingKey {
        case success, message, amount
        case newBalance = "new_balance"
    }
}

struct ChargeIntentResult: Codable {
    let transactionId: String
    let paymentIntentId: String
    let clientSecret: String?
    let amount: Double
    let status: String

    enum CodingKeys: String, CodingKey {
        case transactionId = "transaction_id"
        case paymentIntentId = "payment_intent_id"
        case clientSecret = "client_secret"
        case amount, status
    }
}

struct TransactionStatusResult: Codable {
    let id: String
    let amount: Double
    let status: String
    let completedAt: Date?

    enum CodingKeys: String, CodingKey {
        case id, amount, status
        case completedAt = "completed_at"
    }
}

struct SetupIntentResult: Codable {
    let setupIntentId: String
    let clientSecret: String?
    let status: String

    enum CodingKeys: String, CodingKey {
        case setupIntentId = "setup_intent_id"
        case clientSecret = "client_secret"
        case status
    }
}

struct WithdrawResult: Codable {
    let transactionId: String
    let amount: Double
    let status: String
    
    enum CodingKeys: String, CodingKey {
        case transactionId = "transaction_id"
        case amount, status
    }
}

struct ConnectOnboardingResult: Codable {
    let accountId: String
    let url: String
    let expiresAt: Int?

    enum CodingKeys: String, CodingKey {
        case accountId = "account_id"
        case url
        case expiresAt = "expires_at"
    }
}

struct LeaderboardEntry: Codable {
    let userId: String
    let nickname: String
    let value: Double
    let rank: Int
    
    enum CodingKeys: String, CodingKey {
        case userId = "user_id"
        case nickname, value, rank
    }
}

// MARK: - Comment Model

struct Comment: Codable {
    let id: String
    let planId: String
    let userId: String
    let userNickname: String
    let content: String
    let createdAt: Date

    enum CodingKeys: String, CodingKey {
        case id, content
        case planId = "plan_id"
        case userId = "user_id"
        case userNickname = "user_nickname"
        case createdAt = "created_at"
    }
}



// Pending actions models
struct InvitationItem: Codable {
    let id: String
    let planId: String
    let fromUserId: String
    let message: String?
    let type: String?
    let isFirstTime: Bool?

    enum CodingKeys: String, CodingKey {
        case id, planId, fromUserId, message, type, isFirstTime
    }
}

struct DoubleCheckItem: Codable {
    let planId: String
    let initiatorId: String
    let reason: String?
    let isPending: Bool?

    enum CodingKeys: String, CodingKey {
        case planId, initiatorId, reason, isPending
    }
}

struct SettlementItem: Codable {
    let planId: String
    let isPending: Bool?
    
    enum CodingKeys: String, CodingKey {
        case planId, isPending
    }
}

struct PendingActionsResponse: Codable {
    let invitations: [InvitationItem]?
    let doubleChecks: [DoubleCheckItem]?
    let settlements: [SettlementItem]?
}

// MARK: - Settlement Choice Models

struct SettlementChoiceRequest: Codable {
    let selfAchieved: Bool
    let opponentAchieved: Bool

    enum CodingKeys: String, CodingKey {
        case selfAchieved = "self_achieved"
        case opponentAchieved = "opponent_achieved"
    }
}

struct SettlementChoiceResponse: Codable {
    let id: String
    let planId: String
    let userId: String
    let selfAchieved: Bool
    let opponentAchieved: Bool
    let round: Int
    let createdAt: Date

    enum CodingKeys: String, CodingKey {
        case id
        case planId = "plan_id"
        case userId = "user_id"
        case selfAchieved = "self_achieved"
        case opponentAchieved = "opponent_achieved"
        case round
        case createdAt = "created_at"
    }
}

struct DisputeResponse: Codable {
    let id: String
    let settlementId: String
    let status: String
    let adminNotes: String?
    let refundAmount: Double?
    let refundTransactionId: String?
    let refundMethod: String?
    let externalRefundId: String?
    let refundStatus: String?
    let refundedAt: Date?

    enum CodingKeys: String, CodingKey {
        case id, status
        case settlementId = "settlement_id"
        case adminNotes = "admin_notes"
        case refundAmount = "refund_amount"
        case refundTransactionId = "refund_transaction_id"
        case refundMethod = "refund_method"
        case externalRefundId = "external_refund_id"
        case refundStatus = "refund_status"
        case refundedAt = "refunded_at"
    }
}

struct SettlementSelectionStatus: Codable {
    let planId: String
    let currentRound: Int
    let creatorSubmitted: Bool
    let participantSubmitted: Bool
    let currentUserSubmitted: Bool
    let currentUserAchieved: Bool?
    let matched: Bool
    let settlementCompleted: Bool
    let inArbitration: Bool

    enum CodingKeys: String, CodingKey {
        case planId = "plan_id"
        case currentRound = "current_round"
        case creatorSubmitted = "creator_submitted"
        case participantSubmitted = "participant_submitted"
        case currentUserSubmitted = "current_user_submitted"
        case currentUserAchieved = "current_user_achieved"
        case matched
        case settlementCompleted = "settlement_completed"
        case inArbitration = "in_arbitration"
        case settlementId = "settlement_id"
        case disputeStatus = "dispute_status"
        case disputeReviewDueAt = "dispute_review_due_at"
        case disputeAdminNotes = "dispute_admin_notes"
        case disputeRefundAmount = "dispute_refund_amount"
        case disputeRefundTransactionId = "dispute_refund_transaction_id"
        case disputeRefundMethod = "dispute_refund_method"
        case disputeExternalRefundId = "dispute_external_refund_id"
        case disputeRefundStatus = "dispute_refund_status"
        case disputeRefundedAt = "dispute_refunded_at"
    }

    let settlementId: String?
    let disputeStatus: String?
    let disputeReviewDueAt: Date?
    let disputeAdminNotes: String?
    let disputeRefundAmount: Double?
    let disputeRefundTransactionId: String?
    let disputeRefundMethod: String?
    let disputeExternalRefundId: String?
    let disputeRefundStatus: String?
    let disputeRefundedAt: Date?
}

// Lightweight model for user search results (invite preview)
public struct UserPreview: Codable {
    let id: String
    let email: String?
    let nickname: String?
    let age: Int?
    let gender: String?

    enum CodingKeys: String, CodingKey {
        case id = "user_id"
        case email
        case nickname
        case age
        case gender
    }
}

// MARK: - Invitation Model
public struct Invitation: Codable {
    let id: String
    let planId: String
    let inviterId: String
    let inviterName: String
    let inviteeEmail: String
    let inviteeId: String?
    let status: String
    let sentAt: Date
    let viewedAt: Date?
    let respondedAt: Date?
    
    enum CodingKeys: String, CodingKey {
        case id
        case planId = "plan_id"
        case inviterId = "inviter_id"
        case inviterName = "inviter_name"
        case inviteeEmail = "invitee_email"
        case inviteeId = "invitee_id"
        case status
        case sentAt = "sent_at"
        case viewedAt = "viewed_at"
        case respondedAt = "responded_at"
    }
}

// MARK: - Abandon Plan Models
public struct AbandonPlanRequest: Codable {
    let confirmation: Bool
}

public struct AbandonPlanResult: Codable {
    let success: Bool
    let planId: String
    let status: String
    let refundedAmount: Double?
    let transferredAmount: Double?
    let message: String
    
    enum CodingKeys: String, CodingKey {
        case success
        case planId = "plan_id"
        case status
        case refundedAmount = "refunded_amount"
        case transferredAmount = "transferred_amount"
        case message
    }
}
