import Foundation

class CheckInRepository {
    static let shared = CheckInRepository()
    
    private let apiService = APIService.shared
    private let cacheManager = CacheManager.shared
    private let offlineSyncManager = OfflineSyncManager.shared
    
    private init() {}
    
    // MARK: - Check-In Operations
    
    func createCheckIn(planId: String, weight: Double, note: String?, photoUrl: String?,
        expected: OnlineAuthIdentity, completion: @escaping (Result<CheckInSubmission, Error>) -> Void) {
        let auth = AuthRepository.shared
        guard auth.isCurrent(expected) else { completion(.failure(OnlineAuthSessionChanged())); return }
        let capturedAt = Date()
        let day = CheckInDay.label(at: capturedAt)
        var parameters: [String: Any] = [
            "user_id": expected.ownerId, "plan_id": planId, "weight": weight, "check_in_date": day
        ]
        if let note = note { parameters["note"] = note }
        if let photoUrl = photoUrl { parameters["photo_url"] = photoUrl }
        if offlineSyncManager.isNetworkAvailable() {
            apiService.createCheckIn(parameters: parameters) { [weak self] result in
                guard auth.isCurrent(expected) else { completion(.failure(OnlineAuthSessionChanged())); return }
                switch result {
                case .success(let record):
                    guard record.userId == expected.ownerId, record.planId == planId, !record.id.isEmpty,
                          auth.withCurrent(expected, action: {
                              self?.cacheManager.cacheCheckIn(record)
                              self?.cacheManager.invalidateCache(for: "checkins_\(planId)")
                          }) else { completion(.failure(CheckInResultUnconfirmed())); return }
                    completion(.success(.serverRecorded(record)))
                case .failure(let error): completion(.failure(error))
                }
            }
        } else {
            guard let localID = offlineSyncManager.saveOfflineCheckIn(identity: expected, planId: planId,
                weight: weight, note: note, photoUrl: photoUrl, capturedAt: capturedAt, checkInDay: day),
                auth.isCurrent(expected) else { completion(.failure(OnlineAuthSessionChanged())); return }
            completion(.success(.localSaved(id: localID, day: day)))
        }
    }

    func historySnapshot() -> OfflineHistorySnapshot { offlineSyncManager.historySnapshot() }

    func getCheckInHistory(planId: String, userId: String? = nil, forceRefresh: Bool = false, requireServerResponse: Bool = false, completion: @escaping (Result<[CheckIn], Error>) -> Void) {
        guard let identity = AuthRepository.shared.onlineSession()?.identity else { completion(.failure(OnlineAuthSessionChanged())); return }
        let requestedOwner = userId ?? identity.ownerId
        // Try cache first if not forcing refresh
        if !forceRefresh, let cachedCheckIns = cacheManager.getCachedCheckIns(planId: planId) {
            let filteredCheckIns = cachedCheckIns.filter { $0.userId == requestedOwner && $0.planId == planId }
            completion(.success(filteredCheckIns))
            return
        }
        
        // Fetch from API
        apiService.getCheckInHistory(planId: planId, userId: requestedOwner) { [weak self] result in
            guard AuthRepository.shared.isCurrent(identity) else { completion(.failure(OnlineAuthSessionChanged())); return }
            switch result {
            case .success(let checkIns):
                let scoped = checkIns.filter { $0.userId == requestedOwner && $0.planId == planId }
                guard AuthRepository.shared.withCurrent(identity, action: {
                    self?.cacheManager.cacheCheckIns(scoped, planId: planId)
                }) else { completion(.failure(OnlineAuthSessionChanged())); return }
                completion(.success(scoped))
                
            case .failure(let error):
                // If API fails, try to return cached data
                if !requireServerResponse, let cachedCheckIns = self?.cacheManager.getCachedCheckIns(planId: planId) {
                    let filteredCheckIns = cachedCheckIns.filter { $0.userId == requestedOwner && $0.planId == planId }
                    completion(.success(filteredCheckIns))
                } else {
                    completion(.failure(error))
                }
            }
        }
    }
    
    func getProgress(planId: String, userId: String, completion: @escaping (Result<ProgressStats, Error>) -> Void) {
        apiService.getProgress(planId: planId, userId: userId, completion: completion)
    }
    
    func uploadCheckInPhoto(checkInId: String, imageData: Data, completion: @escaping (Result<String, Error>) -> Void) {
        apiService.uploadCheckInPhoto(checkInId: checkInId, imageData: imageData, completion: completion)
    }
    
    func reviewCheckIn(checkInId: String, approved: Bool, comment: String?, completion: @escaping (Result<Void, Error>) -> Void) {
        apiService.reviewCheckIn(checkInId: checkInId, approved: approved, comment: comment, completion: completion)
    }
    
    // MARK: - Offline Sync
    
    func syncOfflineCheckIns(completion: @escaping (Bool, Int, Int) -> Void) {
        offlineSyncManager.forceSyncNow(completion: completion)
    }
    
    func getPendingSyncCount() -> Int {
        return offlineSyncManager.getPendingSyncCount()
    }
}

// Device calendar date, captured once for the current action.
enum CheckInDay {
    static func label(at date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = timeZone
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter.string(from: date)
    }
}


enum CheckInSubmission {
    case serverRecorded(CheckIn)
    case localSaved(id: String, day: String)
}
struct CheckInResultUnconfirmed: LocalizedError {
    var errorDescription: String? { "打卡结果待确认，请查看历史" }
}
