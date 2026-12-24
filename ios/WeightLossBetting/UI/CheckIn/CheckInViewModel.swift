import Foundation

enum CheckInState {
    case idle
    case loading
    case completed(OnlineAuthIdentity, CheckInSummary)
    case error(String)
}

enum PhotoUploadState {
    case idle
    case loading
    case success(String)
    case error(String)
}

class CheckInViewModel {
    private let checkInRepository = CheckInRepository.shared
    private let bettingPlanRepository = BettingPlanRepository.shared
    private let recommendationRepository = RecommendationRepository.shared
    
    var onCheckInStateChanged: ((CheckInState) -> Void)?
    var onPhotoUploadStateChanged: ((PhotoUploadState) -> Void)?
    
    private(set) var checkInState: CheckInState = .idle {
        didSet {
            onCheckInStateChanged?(checkInState)
        }
    }
    
    private(set) var photoUploadState: PhotoUploadState = .idle {
        didSet {
            onPhotoUploadStateChanged?(photoUploadState)
        }
    }
    
    private var uploadedPhotoUrl: String?
    private var pendingPhotoData: Data?
    private var photoIdentity: OnlineAuthIdentity?
    private var currentPlanId: String?  // 当前进行中的计划 ID
    
    // MARK: - Photo Upload
    
    func uploadPhoto(imageData: Data) {
        guard let identity = AuthRepository.shared.onlineSession()?.identity else { return }
        pendingPhotoData = imageData
        photoIdentity = identity
        photoUploadState = .success("pending")
    }

    // MARK: - Check-In
    
    /// 加载最近的一个进行中的计划
    func loadActivePlan(userId: String, completion: @escaping (Bool) -> Void) {
        guard let identity = AuthRepository.shared.onlineSession()?.identity, identity.ownerId == userId else { return }
        bettingPlanRepository.getUserBettingPlans(userId: userId, forceRefresh: true) { [weak self] (result: Result<[BettingPlan], Error>) in
            guard AuthRepository.shared.isCurrent(identity) else { return }
            switch result {
            case .success(let plans):
                // 过滤出进行中的计划，按创建时间排序，取最近的一个
                let activePlans = plans.filter { $0.status == .active }
                    .sorted { $0.createdAt > $1.createdAt }
                
                if let latestPlan = activePlans.first {
                    self?.currentPlanId = latestPlan.id
                    print("✅ Loaded latest active plan: \(latestPlan.id)")
                    completion(true)
                } else {
                    self?.currentPlanId = nil
                    print("⚠️ No active plans found")
                    completion(false)
                }
                
            case .failure(let error):
                print("❌ Failed to load active plans: \(error)")
                self?.currentPlanId = nil
                completion(false)
            }
        }
    }
    
    /// 自动打卡到最近的一个进行中的计划
    func createAutoCheckIn(weight: Double, note: String?) {
        guard let planId = currentPlanId else {
            checkInState = .error("暂无进行中的计划，请先创建或加入计划")
            return
        }
        
        createCheckIn(planId: planId, weight: weight, note: note)
    }

    func createCheckInForAllActivePlans(weight: Double, note: String?) {
        submit(plans: nil, weight: weight, note: note)
    }

    func createCheckIn(planId: String, weight: Double, note: String?) {
        submit(plans: [planId], weight: weight, note: note)
    }

    private func submit(plans: [String]?, weight: Double, note: String?) {
        guard weight.isFinite && weight >= 30 && weight <= 300 else {
            checkInState = .error("体重必须在30-300kg之间"); return
        }
        if case .loading = checkInState { return }
        guard let identity = AuthRepository.shared.onlineSession()?.identity else {
            checkInState = .error("请先登录"); return
        }
        let imageData = photoIdentity == identity ? pendingPhotoData : nil
        checkInState = .loading
        func submitPlans(_ selected: [String]) {
            guard AuthRepository.shared.isCurrent(identity) else { return }
            guard !selected.isEmpty else { self.checkInState = .error("没有进行中的计划"); return }
            var summary = CheckInSummary()
            var lastError = "打卡结果待确认，请查看历史"
            func next(_ index: Int) {
                guard AuthRepository.shared.isCurrent(identity) else { return }
                if index == selected.count {
                    if summary.server + summary.local == 0 {
                        self.checkInState = .error(selected.count == 1 ? lastError : summary.message)
                    } else {
                        self.pendingPhotoData = nil
                        self.photoIdentity = nil
                        self.checkInState = .completed(identity, summary)
                        if summary.server > 0 && AuthRepository.shared.isCurrent(identity) {
                            self.refreshRecommendation()
                        }
                    }
                    return
                }
                self.checkInRepository.createCheckIn(planId: selected[index], weight: weight, note: note,
                    photoUrl: nil, expected: identity) { result in
                    DispatchQueue.main.async {
                        guard AuthRepository.shared.isCurrent(identity) else { return }
                        switch result {
                        case .success(.localSaved):
                            summary.local += 1
                            if imageData != nil { summary.localPhoto += 1 }
                            next(index + 1)
                        case .success(.serverRecorded(let record)):
                            summary.server += 1
                            guard let photo = imageData else { next(index + 1); return }
                            self.checkInRepository.uploadCheckInPhoto(checkInId: record.id, imageData: photo) { upload in
                                DispatchQueue.main.async {
                                    guard AuthRepository.shared.isCurrent(identity) else { return }
                                    if case .failure = upload { summary.photoFailed += 1 }
                                    next(index + 1)
                                }
                            }
                        case .failure(let error):
                            if error is CheckInResultUnconfirmed { summary.unconfirmed += 1 }
                            else { summary.failed += 1 }
                            lastError = error is CheckInResultUnconfirmed ? error.localizedDescription : self.parseErrorMessage(error)
                            next(index + 1)
                        }
                    }
                }
            }
            next(0)
        }
        if let selected = plans { submitPlans(selected) }
        else {
            bettingPlanRepository.getUserBettingPlans(userId: identity.ownerId, forceRefresh: true) { result in
                DispatchQueue.main.async {
                    guard AuthRepository.shared.isCurrent(identity) else { return }
                    switch result {
                    case .success(let records): submitPlans(records.filter { $0.status == .active }.map { $0.id })
                    case .failure(let error): self.checkInState = .error(error.localizedDescription)
                    }
                }
            }
        }
    }

    /// Refresh recommendation after check-in
    private func refreshRecommendation() {
        print("🔵 [CheckInVM] Refreshing recommendation after check-in...")
        recommendationRepository.refreshRecommendation { result in
            switch result {
            case .success:
                print("✅ [CheckInVM] Recommendation refreshed successfully")
            case .failure(let error):
                print("⚠️ [CheckInVM] Failed to refresh recommendation: \(error.localizedDescription)")
            }
        }
    }
    
    private func parseErrorMessage(_ error: Error) -> String {
        let errorString = error.localizedDescription
        
        if errorString.contains("already checked in") || errorString.contains("重复打卡") {
            return "今日已打卡,请明天再来"
        } else if errorString.contains("out of range") || errorString.contains("日期") {
            return "打卡日期不在计划期间内"
        } else if errorString.contains("balance") || errorString.contains("余额") {
            return "账户余额不足"
        } else {
            return "打卡失败: \(errorString)"
        }
    }
}


struct CheckInSummary {
    var server = 0
    var local = 0
    var unconfirmed = 0
    var photoFailed = 0
    var failed = 0
    var localPhoto = 0
    var message: String {
        var parts: [String] = []
        if server > 0 {
            if server == 1 && photoFailed == 1 { parts.append("打卡已记录，照片未上传") }
            else if server == 1 { parts.append("打卡已记录") }
            else if photoFailed > 0 { parts.append("已记录 \(server) 个计划，\(photoFailed) 个照片未上传") }
            else { parts.append("已记录 \(server) 个计划") }
        }
        if local > 0 { parts.append(local == 1 ? "体重本机已保存·待同步" : "\(local) 个计划本机已保存·待同步") }
        if localPhoto > 0 { parts.append("本机记录的照片未上传") }
        if failed > 0 { parts.append("\(failed) 个计划未记录") }
        if unconfirmed > 0 { parts.append("\(unconfirmed) 个计划结果待确认，请查看历史") }
        return parts.joined(separator: "；")
    }
}
