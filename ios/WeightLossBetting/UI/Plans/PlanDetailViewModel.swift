import Foundation

class PlanDetailViewModel {
    
    // MARK: - Properties
    
    private let repository = BettingPlanRepository.shared
    private var planId: String
    
    var plan: BettingPlan?
    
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
    
    private var identity: OnlineAuthIdentity?
    private var submitting = false
    private var revision = 0
    var onDecisionFinished: ((String) -> Void)?

    func setPlanId(_ planId: String) {
        revision += 1
        self.planId = planId
        identity = nil
        plan = nil
        submitting = false
    }

    func loadPlanDetail(forceRefresh: Bool = true) {
        guard !submitting else { return }
        revision += 1
        let ticket = revision
        identity = nil
        plan = nil
        guard let session = AuthRepository.shared.onlineSession() else {
            onDecisionFinished?("请重新登录后打开计划。")
            return
        }
        onLoadingChanged?(true)
        repository.getBettingPlan(planId: planId, forceRefresh: forceRefresh) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self, ticket == self.revision else { return }
                self.onLoadingChanged?(false)
                guard AuthRepository.shared.isCurrent(session.identity), case .success(let plan) = result,
                      plan.id == self.planId else {
                    self.onDecisionFinished?("无法核对最新状态，请重新打开计划。")
                    return
                }
                self.identity = session.identity
                self.plan = plan
                self.onPlanUpdated?(plan)
            }
        }
    }
    func acceptPlan(initialWeight: String, targetWeight: String) {
        guard !submitting else { return }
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
        
        onLoadingChanged?(true)
        
        repository.acceptBettingPlan(planId: planId, parameters: parameters) { [weak self] result in
            DispatchQueue.main.async {
                self?.onLoadingChanged?(false)
                
                switch result {
                case .success(let plan):
                    self?.plan = plan
                    self?.onActionSuccess?("计划接受成功")
                    self?.onPlanUpdated?(plan)
                    
                case .failure(let error):
                    // 先获取原始错误消息（不要调用parseError修改）
                    let rawErrorStr = error.localizedDescription
                    
                    if let failure = error as? NetworkError, case .serverError(409, _) = failure {
                        self?.onDecisionFinished?("邀请状态已变化，请重新打开计划核对加入结果。")
                        return
                    }
                    // 402错误表示余额不足，兜底逻辑（预校验已经处理了大部分情况，这里是兜底）
                    if rawErrorStr.range(of: "402", options: .caseInsensitive) != nil {
                        let requiredAmount = self?.plan?.betAmount ?? 1.0
                        self?.onPaymentRequired?(requiredAmount)
                        return // 直接返回，不弹普通错误提示
                    }
                    
                    // 其他错误调用parseError处理
                    let errorMessage = self?.parseError(error) ?? rawErrorStr
                    self?.onError?(errorMessage)
                }
            }
        }
    }
    
    func decide(_ action: PlanDecision, shown: BettingPlan) {
        guard !submitting else { return }
        guard let identity = identity, AuthRepository.shared.isCurrent(identity),
              let plan = plan, shown.id == planId, plan.id == shown.id,
              shown.status == plan.status, action.allows(plan, owner: identity.ownerId) else {
            onDecisionFinished?("账号或计划状态已变化，请重新打开计划。")
            return
        }
        submitting = true
        onLoadingChanged?(true)
        let ticket = revision
        repository.decide(planId: planId, action: action, identity: identity) { [weak self] code, progress in
            guard let self = self, ticket == self.revision else { return }
            guard AuthRepository.shared.isCurrent(identity) else {
                self.onDecisionFinished?("账号已变化，请重新打开计划。")
                return
            }
            let message = code == 200 ? action.success :
                PlanProgressResponse.feedback(code: code, planId: plan.id, progress: progress)
            self.onDecisionFinished?(message)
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
