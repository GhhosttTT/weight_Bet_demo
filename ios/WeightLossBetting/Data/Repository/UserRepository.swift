import Foundation

class UserRepository {
    static let shared = UserRepository()
    
    private let apiService = APIService.shared
    private let cacheManager = CacheManager.shared
    
    private init() {}
    
    // MARK: - User Profile
    
    func getUserProfile(userId: String, forceRefresh: Bool = false, completion: @escaping (Result<User, Error>) -> Void) {
        guard let started = AuthRepository.shared.onlineSession(), started.identity.ownerId == userId else {
            completion(.failure(OnlineAuthSessionChanged())); return
        }
        apiService.getUserProfile(userId: userId) { result in
            guard AuthRepository.shared.isCurrent(started.identity) else {
                completion(.failure(OnlineAuthSessionChanged())); return
            }
            if case .success(let user) = result, user.id != userId {
                completion(.failure(OnlineAuthSessionChanged())); return
            }
            completion(result)
        }
    }

    func updateUserProfile(userId: String, parameters: [String: Any], completion: @escaping (Result<User, Error>) -> Void) {
        apiService.updateUserProfile(userId: userId, parameters: parameters) { [weak self] result in
            switch result {
            case .success(let user):
                // Update cache
                self?.cacheManager.cacheUser(user)
                // Invalidate old cache
                self?.cacheManager.invalidateCache(for: "user_\(userId)")
                completion(.success(user))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func bindPaymentMethod(userId: String, parameters: [String: Any], completion: @escaping (Result<Void, Error>) -> Void) {
        apiService.bindPaymentMethod(userId: userId, parameters: parameters, completion: completion)
    }

    func deleteUserAccount(userId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        apiService.deleteUserAccount(userId: userId, completion: completion)
    }
    
    func searchUserByEmail(email: String, completion: @escaping (Result<UserPreview, Error>) -> Void) {
        apiService.searchUserByEmail(email: email) { result in
            switch result {
            case .success(let userPreview):
                // Cache the preview if needed (skip heavy full user cache)
                // Optionally map to a lightweight cache entry
                completion(.success(userPreview))
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
}
