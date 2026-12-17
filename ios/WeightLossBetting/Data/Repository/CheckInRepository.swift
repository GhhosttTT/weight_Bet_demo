import Foundation

class CheckInRepository {
    static let shared = CheckInRepository()
    
    private let apiService = APIService.shared
    private let cacheManager = CacheManager.shared
    private let offlineSyncManager = OfflineSyncManager.shared
    
    private init() {}
    
    // MARK: - Check-In Operations
    
    static func dateKey(_ date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.timeZone = timeZone
        return formatter.string(from: date)
    }

    func createCheckIn(planId: String, weight: Double, note: String?, photoUrl: String?, submittedDate: String = CheckInRepository.dateKey(Date()), completion: @escaping (Result<CheckIn, Error>) -> Void) {
        guard let userId = AuthRepository.shared.getCurrentUserId() else {
            completion(.failure(NSError(domain: "CheckInRepository", code: -1, userInfo: [NSLocalizedDescriptionKey: "User not logged in"])))
            return
        }
        
        var parameters: [String: Any] = [
            "user_id": userId,
            "plan_id": planId,
            "weight": weight,
            "check_in_date": submittedDate
        ]
        
        if let note = note {
            parameters["note"] = note
        }
        
        if let photoUrl = photoUrl {
            parameters["photo_url"] = photoUrl
        }
        
        // Check if online
        if offlineSyncManager.isNetworkAvailable() {
            // Create check-in online
            apiService.createCheckIn(parameters: parameters) { [weak self] result in
                switch result {
                case .success(let checkIn):
                    // Cache the check-in
                    self?.cacheManager.cacheCheckIn(checkIn)
                    // Invalidate check-ins cache for this plan
                    self?.cacheManager.invalidateCache(for: "checkins_\(planId)")
                    completion(.success(checkIn))
                    
                case .failure(let error):
                    completion(.failure(error))
                }
            }
        } else {
            // Save to offline queue
            offlineSyncManager.saveOfflineCheckIn(
                planId: planId,
                weight: weight,
                note: note,
                photoUrl: photoUrl
            )
            
            // Create a temporary check-in object for UI
            let tempCheckIn = CheckIn(
                id: "offline-" + UUID().uuidString,
                userId: userId,
                planId: planId,
                weight: weight,
                checkInDate: Date(),
                photoUrl: photoUrl,
                note: note,
                reviewStatus: .pending,
                reviewerId: nil,
                reviewComment: nil,
                createdAt: Date()
            )
            
            completion(.success(tempCheckIn))
        }
    }
    
    func getCheckInHistory(planId: String, userId: String? = nil, forceRefresh: Bool = false, completion: @escaping (Result<[CheckIn], Error>) -> Void) {
        // Authorization and approval state are evaluated by the server, not by the
        // device-wide plan cache. Never fall back to that cache on 401/403 or offline.
        guard let session = RecommendationCacheManager.currentSessionKey(),
              let viewer = AuthRepository.shared.getCurrentUserId() else {
            completion(.failure(historySessionError))
            return
        }

        apiService.getCheckInHistory(planId: planId, userId: userId ?? viewer) { result in
            guard RecommendationCacheManager.currentSessionKey() == session else {
                completion(.failure(self.historySessionError))
                return
            }
            completion(result)
        }
    }

    private var historySessionError: NSError {
        NSError(domain: "CheckInRepository", code: 401,
                userInfo: [NSLocalizedDescriptionKey: "登录状态已变更，请重试"])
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
