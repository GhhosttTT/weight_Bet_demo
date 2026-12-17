import Foundation

class PlanDetailViewModel {
    
    // MARK: - Properties
    
    private let repository = BettingPlanRepository.shared
    private var planId: String
    private var detailRequestID: UUID?
    private var acceptingPlan = false
    private var cancellingPlan = false
    private var confirmingPlan = false
    
    var plan: BettingPlan?
    
    var onPlanLoadStarted: (() -> Void)?
    var onPlanLoadFailed: ((Error) -> Void)?
    var onPlanActionNeedsRefresh: ((String) -> Void)?
    var onPlanUpdated: ((BettingPlan) -> Void)?
    var onError: ((String) -> Void)?
    var onLoadingChanged: ((Bool) -> Void)?
    var onActionSuccess: ((String) -> Void)?
    var onPaymentRequired: ((Double) -> Void)? // 余额不足时回调，参数为需要充值的金额
    
    // MARK: - Initialization
    
    init(planId: String = "") {
        self.planId = planId
    }
    
    // MARK: - Public Methods
    
    func setPlanId(_ planId: String) {
        self.planId = planId
    }
    
    func loadPlanDetail() {
        let requestID = UUID()
        let requester = AuthRepository.shared.getCurrentUserId()
        detailRequestID = requestID
        plan = nil
        onPlanLoadStarted?()
        onLoadingChanged?(true)

        repository.getBettingPlan(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                guard let self, self.detailRequestID == requestID else { return }
                self.onLoadingChanged?(false)
                guard requester != nil && AuthRepository.shared.getCurrentUserId() == requester else {
                    self.onPlanLoadFailed?(NetworkError.unauthorizedError("登录状态已变更，请重新登录。"))
                    return
                }
                switch result {
                case .success(let plan):
                    if plan.status == .pending, plan.participantId != nil, plan.creatorId != requester {
                        // A pending row with a participant cannot be accepted again.
                        self.onPlanLoadFailed?(NetworkError.serverError(409, "这条计划已有参与者，无法从当前邀请继续。"))
                        return
                    }
                    self.plan = plan
                    self.onPlanUpdated?(plan)
                case .failure(let error):
                    self.onPlanLoadFailed?(error)
                }
            }
        }
    }

    func acceptPlan(initialWeight: String, targetWeight: String) {
        guard !acceptingPlan, let currentUser = AuthRepository.shared.getCurrentUserId(),
              let existing = plan, existing.status == .pending else { return }
        let requestedPlan = planId
        // Validate inputs
        guard let initialWeightValue = Double(initialWeight), initialWeightValue.isFinite, initialWeightValue >= 30, initialWeightValue <= 300 else {
            onError?("初始体重必须在 30-300 kg 之间")
            return
        }
        
        guard let targetWeightValue = Double(targetWeight), targetWeightValue.isFinite, targetWeightValue >= 30, targetWeightValue <= 300 else {
            onError?("目标体重必须在 30-300 kg 之间")
            return
        }
        
        guard targetWeightValue < initialWeightValue else {
            onError?("目标体重必须小于初始体重")
            return
        }
        
        // 后端期望的参数格式：扁平结构
        // {
        //   "initial_weight": 60,
        //   "target_weight": 55
        // }
        let parameters: [String: Any] = [
            "initial_weight": initialWeightValue,
            "target_weight": targetWeightValue
        ]
        
        acceptingPlan = true
        onLoadingChanged?(true)
        repository.acceptBettingPlan(planId: requestedPlan, parameters: parameters) { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                self.acceptingPlan = false
                guard self.planId == requestedPlan else { return }
                self.onLoadingChanged?(false)
                guard AuthRepository.shared.getCurrentUserId() == currentUser else {
                    self.plan = nil
                    self.onPlanLoadFailed?(NetworkError.unauthorizedError("登录状态已变更，请重新登录。"))
                    return
                }

                switch result {
                case .success(let confirmed) where confirmed.id == requestedPlan &&
                    confirmed.participantId == currentUser &&
                    [.pendingConfirmation, .active].contains(confirmed.status):
                    self.plan = confirmed
                    self.onPlanUpdated?(confirmed)
                    self.onActionSuccess?("计划接受成功")
                case .failure(let error):
                    switch error as? NetworkError {
                    case .serverError(402, _)?:
                        self.onError?(error.localizedDescription)
                    case .unauthorizedError?:
                        self.plan = nil
                        self.onPlanLoadFailed?(error)
                    case .serverError(400...499, let message)?:
                        self.plan = nil
                        self.onPlanActionNeedsRefresh?("\(message)请重新加载计划确认当前状态。")
                    default:
                        self.showUnconfirmedAcceptance()
                    }
                default:
                    self.showUnconfirmedAcceptance()
                }
            }
        }
    }

    private func showUnconfirmedAcceptance() {
        plan = nil
        onPlanActionNeedsRefresh?("暂未确认是否已接受。请先重新加载计划确认状态，不要重复提交。")
    }

    func confirmPlan() {
        guard !confirmingPlan, !cancellingPlan, let plan,
              let userID = AuthRepository.shared.getCurrentUserId(),
              plan.creatorId == userID, plan.status == .pendingConfirmation,
              let participantID = plan.participantId else { return }
        let requestedPlan = planId
        confirmingPlan = true
        onLoadingChanged?(true)

        repository.confirmBettingPlan(planId: requestedPlan) { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                self.confirmingPlan = false
                guard self.planId == requestedPlan else { return }
                self.onLoadingChanged?(false)
                self.plan = nil
                guard AuthRepository.shared.getCurrentUserId() == userID else {
                    self.onPlanLoadFailed?(NetworkError.unauthorizedError("登录状态已变更，请重新登录。"))
                    return
                }

                switch result {
                case .success(let confirmed) where confirmed.id == requestedPlan &&
                    confirmed.status == .active && confirmed.creatorId == userID &&
                    confirmed.participantId == participantID:
                    self.plan = confirmed
                    self.onPlanUpdated?(confirmed)
                    self.onActionSuccess?("计划已确认，开始生效")
                case .failure(let error):
                    switch error as? NetworkError {
                    case .unauthorizedError?:
                        self.onPlanLoadFailed?(error)
                    case .serverError(400...499, let message)?:
                        self.onPlanActionNeedsRefresh?("\(message)请重新加载计划确认当前状态。")
                    default:
                        self.showUnconfirmedStart()
                    }
                default:
                    self.showUnconfirmedStart()
                }
            }
        }
    }

    private func showUnconfirmedStart() {
        onPlanActionNeedsRefresh?("暂未确认计划是否已开始。请先重新加载计划确认状态，不要重复提交。")
    }

    func rejectPlan() {
        onLoadingChanged?(true)
        
        repository.rejectBettingPlan(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                self?.onLoadingChanged?(false)
                
                switch result {
                case .success:
                    self?.onActionSuccess?("计划已拒绝")
                    self?.loadPlanDetail()
                    
                case .failure(let error):
                    self?.onError?(error.localizedDescription)
                }
            }
        }
    }
    
    func cancelPlan() {
        guard !cancellingPlan, !confirmingPlan, let plan, let userID = AuthRepository.shared.getCurrentUserId(),
              plan.creatorId == userID,
              [.pending, .pendingConfirmation].contains(plan.status) else { return }
        let requestedPlan = planId
        cancellingPlan = true
        onLoadingChanged?(true)

        repository.cancelBettingPlan(planId: requestedPlan) { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                self.cancellingPlan = false
                guard self.planId == requestedPlan else { return }
                self.onLoadingChanged?(false)
                self.plan = nil
                guard AuthRepository.shared.getCurrentUserId() == userID else {
                    self.onPlanLoadFailed?(NetworkError.unauthorizedError("登录状态已变更，请重新登录。"))
                    return
                }

                switch result {
                case .success:
                    let message = plan.betAmount > 0 ? "计划已取消，赌金已返还" : "计划已取消"
                    self.onActionSuccess?(message)
                    self.loadPlanDetail()
                case .failure(let error):
                    switch error as? NetworkError {
                    case .unauthorizedError?:
                        self.onPlanLoadFailed?(error)
                    case .serverError(400...499, let message)?:
                        self.onPlanActionNeedsRefresh?("\(message)请重新加载计划确认当前状态。")
                    default:
                        self.onPlanActionNeedsRefresh?("暂未确认计划是否已取消。请先重新加载计划确认状态，不要重复提交。")
                    }
                }
            }
        }
    }

    func revokePlan() {
        onLoadingChanged?(true)

        repository.revokeBettingPlan(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                self?.onLoadingChanged?(false)
                switch result {
                case .success:
                    self?.onActionSuccess?("计划已撤销，赌金已返还")
                    self?.loadPlanDetail()
                case .failure(let error):
                    self?.onError?(error.localizedDescription)
                }
            }
        }
    }
    
    func giveUpPlan() {
        onLoadingChanged?(true)
        
        repository.giveUpBettingPlan(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                self?.onLoadingChanged?(false)
                
                switch result {
                case .success:
                    self?.onActionSuccess?("你已放弃本计划，视为认输")
                    self?.loadPlanDetail()
                    
                case .failure(let error):
                    self?.onError?(error.localizedDescription)
                }
            }
        }
    }
    
    func abandonPlan(confirmation: Bool) {
        onLoadingChanged?(true)
        
        repository.abandonPlan(planId: planId, confirmation: confirmation) { [weak self] result in
            DispatchQueue.main.async {
                self?.onLoadingChanged?(false)
                
                switch result {
                case .success(let abandonResult):
                    self?.onActionSuccess?(abandonResult.message)
                    self?.loadPlanDetail()
                    
                case .failure(let error):
                    let errorMessage = self?.parseError(error) ?? error.localizedDescription
                    self?.onError?(errorMessage)
                }
            }
        }
    }
    
    // MARK: - User Info Accessors
    
    func getCreatorNicknameAndEmail() -> (String?, String?) {
        // 直接使用 plan 中的缓存数据（后端已填充）
        return (plan?.creatorNickname, plan?.creatorEmail)
    }
    
    func getParticipantNicknameAndEmail() -> (String?, String?) {
        // 直接使用 plan 中的缓存数据（后端已填充）
        return (plan?.participantNickname, plan?.participantEmail)
    }
    
    private func parseError(_ error: Error) -> String {
        let errorString = error.localizedDescription
        if errorString.contains("insufficient") || errorString.contains("余额不足") {
            return "账户余额不足,请先充值"
        }
        return errorString
    }
}
