import Foundation

enum CheckInState {
    case idle
    case loading
    case success(CheckIn)
    case savedWithPhotoError(String)
    case needsHistoryCheck(String)
    case planEnded
    case existingRecord(hasUnsubmittedPhoto: Bool)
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
    
    private struct Attempt {
        let planID: String
        let userID: String
        let date: String
        let session: String
    }

    private var unresolvedAttempt: Attempt?
    private var foundExistingRecord = false
    private var savedCheckInAwaitingPhoto: CheckIn?
    private var pendingPhotoData: Data?
    private var currentPlanId: String?  // 当前进行中的计划 ID
    
    // MARK: - Photo Upload
    
    func uploadPhoto(
        imageData: Data,
        checkInId: String? = nil,
        completion: ((Result<String, Error>) -> Void)? = nil
    ) {
        // 选图时先暂存，创建打卡后使用服务端返回的真实 ID 上传。
        guard let checkInId = checkInId else {
            pendingPhotoData = imageData
            photoUploadState = .success("pending")
            return
        }

        photoUploadState = .loading
        
        checkInRepository.uploadCheckInPhoto(checkInId: checkInId, imageData: imageData) { [weak self] result in
            DispatchQueue.main.async {
                switch result {
                case .success(let photoUrl):
                    self?.photoUploadState = completion == nil ? .success(photoUrl) : .idle
                    completion?(.success(photoUrl))
                    
                case .failure(let error):
                    self?.photoUploadState = completion == nil ? .error(error.localizedDescription) : .idle
                    completion?(.failure(error))
                }
            }
        }
    }
    
    // MARK: - Check-In
    
    /// 加载最近的一个进行中的计划
    func loadActivePlan(userId: String, completion: @escaping (Bool) -> Void) {
        bettingPlanRepository.getUserBettingPlans(userId: userId, forceRefresh: true) { [weak self] (result: Result<[BettingPlan], Error>) in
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

    /// 未指定计划时，给所有进行中的计划创建同一条打卡记录，与 Android 行为保持一致。
    func createCheckInForAllActivePlans(weight: Double, note: String?) {
        guard weight.isFinite && weight >= 30 && weight <= 300 else {
            checkInState = .error("体重必须在30-300kg之间")
            return
        }

        guard let userId = AuthRepository.shared.getCurrentUserId(), !userId.isEmpty else {
            checkInState = .error("请先登录")
            return
        }

        checkInState = .loading
        bettingPlanRepository.getUserBettingPlans(userId: userId, status: "active", forceRefresh: true) { [weak self] result in
            guard let self = self else { return }
            switch result {
            case .failure(let error):
                DispatchQueue.main.async {
                    self.checkInState = .error(error.localizedDescription)
                }
            case .success(let plans):
                let activePlans = plans.filter { $0.status == .active }
                guard !activePlans.isEmpty else {
                    DispatchQueue.main.async {
                        self.checkInState = .error("没有进行中的计划")
                    }
                    return
                }

                var successCount = 0
                var photoFailureCount = 0
                var lastCheckIn: CheckIn?
                let photoData = self.pendingPhotoData

                func submitNext(_ index: Int) {
                    guard index < activePlans.count else {
                        DispatchQueue.main.async {
                            self.pendingPhotoData = nil
                            if successCount > 0, let lastCheckIn = lastCheckIn {
                                if photoData != nil && photoFailureCount > 0 {
                                    self.photoUploadState = .error("有 \(photoFailureCount) 个计划的照片上传失败")
                                } else if photoData != nil {
                                    self.photoUploadState = .success("uploaded")
                                }
                                self.checkInState = .success(lastCheckIn)
                                self.refreshRecommendation()
                            } else {
                                self.checkInState = .error("所有计划打卡失败")
                            }
                        }
                        return
                    }

                    let plan = activePlans[index]
                    self.checkInRepository.createCheckIn(
                        planId: plan.id,
                        weight: weight,
                        note: note,
                        photoUrl: nil
                    ) { createResult in
                        switch createResult {
                        case .success(let checkIn):
                            successCount += 1
                            lastCheckIn = checkIn
                            guard let photoData = photoData else {
                                submitNext(index + 1)
                                return
                            }
                            self.checkInRepository.uploadCheckInPhoto(checkInId: checkIn.id, imageData: photoData) { uploadResult in
                                if case .failure = uploadResult {
                                    photoFailureCount += 1
                                }
                                submitNext(index + 1)
                            }
                        case .failure:
                            submitNext(index + 1)
                        }
                    }
                }

                submitNext(0)
            }
        }
    }
    
    func createCheckIn(planId: String, weight: Double, note: String?) {
        if case .loading = checkInState { return }
        guard !foundExistingRecord else { return }
        if unresolvedAttempt != nil {
            recheckSubmittedHistory()
            return
        }
        if savedCheckInAwaitingPhoto != nil {
            retrySavedPhoto()
            return
        }
        guard weight.isFinite && weight >= 30 && weight <= 300 else {
            checkInState = .error("体重必须在30-300kg之间")
            return
        }
        guard let userID = AuthRepository.shared.getCurrentUserId(),
              let session = RecommendationCacheManager.currentSessionKey() else {
            checkInState = .error("请先登录")
            return
        }

        let attempt = Attempt(planID: planId, userID: userID,
                              date: CheckInRepository.dateKey(Date()), session: session)
        checkInState = .loading
        checkInRepository.createCheckIn(
            planId: planId, weight: weight, note: note, photoUrl: nil, submittedDate: attempt.date
        ) { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                guard self.isCurrent(attempt) else { return }
                switch result {
                case .success(let checkIn):
                    if checkIn.id.hasPrefix("offline-") || self.pendingPhotoData == nil {
                        self.checkInState = .success(checkIn)
                    } else {
                        self.savedCheckInAwaitingPhoto = checkIn
                        self.retrySavedPhoto()
                    }
                    self.refreshRecommendation()
                case .failure(let error):
                    if case .planEnded? = error as? CheckInWriteError {
                        self.checkInState = .planEnded
                    } else if self.requiresHistoryCheck(error) {
                        self.unresolvedAttempt = attempt
                        self.checkInState = .needsHistoryCheck("暂未确认打卡是否已保存，请先核对打卡记录，不要重复提交。")
                    } else {
                        self.checkInState = .error(self.parseErrorMessage(error))
                    }
                }
            }
        }
    }

    func recheckSubmittedHistory() {
        if case .loading = checkInState { return }
        guard let attempt = unresolvedAttempt, isCurrent(attempt) else {
            checkInState = .needsHistoryCheck("登录状态已变化，请返回后重新登录。")
            return
        }

        checkInState = .loading
        checkInRepository.getCheckInHistory(planId: attempt.planID, userId: attempt.userID, forceRefresh: true) { [weak self] result in
            DispatchQueue.main.async {
                guard let self, self.isCurrent(attempt) else { return }
                switch result {
                case .success(let records):
                    let dateZone = TimeZone(secondsFromGMT: 0)!
                    let exists = records.contains {
                        $0.planId == attempt.planID && $0.userId == attempt.userID &&
                        CheckInRepository.dateKey($0.checkInDate, timeZone: dateZone) == attempt.date
                    }
                    if exists {
                        self.foundExistingRecord = true
                        self.unresolvedAttempt = nil
                        let hadPhoto = self.pendingPhotoData != nil
                        // History cannot establish which request created the row. Never
                        // attach a staged photo to an existing row in this recovery path.
                        self.pendingPhotoData = nil
                        self.checkInState = .existingRecord(hasUnsubmittedPhoto: hadPhoto)
                    } else {
                        self.checkInState = .needsHistoryCheck("暂未查到这条打卡，原请求可能仍在处理。请稍后再次核对。")
                    }
                case .failure:
                    self.checkInState = .needsHistoryCheck("暂时无法查询打卡记录，不能确认是否已保存。请稍后再次核对。")
                }
            }
        }
    }

    private func isCurrent(_ attempt: Attempt) -> Bool {
        RecommendationCacheManager.currentSessionKey() == attempt.session &&
            AuthRepository.shared.getCurrentUserId() == attempt.userID
    }

    private func requiresHistoryCheck(_ error: Error) -> Bool {
        if case .alreadyRecorded? = error as? CheckInWriteError { return true }
        switch error as? NetworkError {
        case .timeoutError?, .networkError?, .unknownError?, .serverError(500...599, _)?:
            return true
        default:
            return false
        }
    }

    func retrySavedPhoto() {
        guard let record = savedCheckInAwaitingPhoto, let image = pendingPhotoData else { return }
        checkInState = .loading
        uploadPhoto(imageData: image, checkInId: record.id) { [weak self] result in
            guard let self = self else { return }
            switch result {
            case .success:
                self.pendingPhotoData = nil
                self.savedCheckInAwaitingPhoto = nil
                self.checkInState = .success(record)
            case .failure(let error):
                self.checkInState = .savedWithPhotoError(error.localizedDescription)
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
            return errorString
        }
    }
}
