import Foundation

class AuthRepository {
    static let shared = AuthRepository()
    
    private lazy var apiService = APIService.shared // 懒加载，打破循环依赖
    private lazy var cacheManager = CacheManager.shared // 懒加载，打破循环依赖
    private let keychainManager = KeychainManager.shared
    
    private init() {}
    
    // MARK: - Authentication
    
    func login(email: String, password: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        apiService.login(email: email, password: password) { [weak self] result in
            switch result {
            case .success(let authResponse):
                // Save tokens to Keychain
                self?.keychainManager.saveAccessToken(authResponse.accessToken)
                self?.keychainManager.saveRefreshToken(authResponse.refreshToken)
                
                self?.saveUserId(authResponse.userId)
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                print("❌ [AuthRepository] Login failed: \(error.localizedDescription)")
                completion(.failure(error))
            }
        }
    }

    func redeemHandoff(code: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        apiService.redeemHandoff(code: code) { [weak self] result in
            if case .success(let authResponse) = result {
                self?.keychainManager.saveAccessToken(authResponse.accessToken)
                self?.keychainManager.saveRefreshToken(authResponse.refreshToken)
                self?.saveUserId(authResponse.userId)
            }
            completion(result)
        }
    }
    
    func register(email: String, password: String, nickname: String, gender: Gender, age: Int, height: Double, currentWeight: Double, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        apiService.register(
            email: email,
            password: password,
            nickname: nickname,
            gender: gender,
            age: age,
            height: height,
            currentWeight: currentWeight,
            referralCode: referralCode,
            growthSource: growthSource,
            growthCampaign: growthCampaign
        ) { [weak self] result in
            switch result {
            case .success(let authResponse):
                // Save tokens to Keychain
                self?.keychainManager.saveAccessToken(authResponse.accessToken)
                self?.keychainManager.saveRefreshToken(authResponse.refreshToken)
                
                self?.saveUserId(authResponse.userId)
                UserDefaults.standard.removeObject(forKey: "growth_referral_code")
                UserDefaults.standard.removeObject(forKey: "growth_source")
                UserDefaults.standard.removeObject(forKey: "growth_campaign")
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func googleLogin(idToken: String, nonce: String, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        apiService.googleLogin(idToken: idToken, nonce: nonce, referralCode: referralCode, growthSource: growthSource, growthCampaign: growthCampaign) { [weak self] result in
            switch result {
            case .success(let authResponse):
                // Save tokens to Keychain
                self?.keychainManager.saveAccessToken(authResponse.accessToken)
                self?.keychainManager.saveRefreshToken(authResponse.refreshToken)
                
                self?.saveUserId(authResponse.userId)
                UserDefaults.standard.removeObject(forKey: "growth_referral_code")
                UserDefaults.standard.removeObject(forKey: "growth_source")
                UserDefaults.standard.removeObject(forKey: "growth_campaign")
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func refreshToken(completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        guard let refreshToken = keychainManager.getRefreshToken() else {
            completion(.failure(NSError(domain: "AuthRepository", code: -1, userInfo: [NSLocalizedDescriptionKey: "No refresh token found"])))
            return
        }
        
        apiService.refreshToken(refreshToken: refreshToken) { [weak self] result in
            switch result {
            case .success(let authResponse):
                // Update tokens in Keychain
                self?.keychainManager.saveAccessToken(authResponse.accessToken)
                self?.keychainManager.saveRefreshToken(authResponse.refreshToken)
                
                self?.saveUserId(authResponse.userId)
                // Refresh the complete profile before caching; AuthResponse does not contain
                // the user's health and payment fields.
                UserRepository.shared.getUserProfile(userId: authResponse.userId, forceRefresh: true) { [weak self] profileResult in
                    if case .success(let user) = profileResult {
                        self?.cacheManager.cacheUser(user)
                    }
                    // A valid token remains usable when profile refresh is temporarily offline.
                    completion(.success(authResponse))
                }
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func logout() {
        if let refreshToken = keychainManager.getRefreshToken() {
            apiService.logout(refreshToken: refreshToken) { _ in }
        }
        // Clear tokens from Keychain
        keychainManager.deleteAccessToken()
        keychainManager.deleteRefreshToken()
        
        TokenManager.shared.clearUserId()
        TokenManager.shared.clearPendingCharge()
        UserDefaults.standard.removeObject(forKey: "currentUserId")
        
        // Clear all cached data
        cacheManager.invalidateAllCache()
        NotificationCenter.default.post(name: .pendingActionsSessionDidEnd, object: nil)
    }
    
    // MARK: - Token Management
    
    func getAccessToken() -> String? {
        return keychainManager.getAccessToken()
    }
    
    func getRefreshToken() -> String? {
        return keychainManager.getRefreshToken()
    }
    
    func isLoggedIn() -> Bool {
        return keychainManager.getAccessToken() != nil
    }
    
    func getCurrentUserId() -> String? {
        return TokenManager.shared.getUserId()
            ?? UserDefaults.standard.string(forKey: "currentUserId")
    }

    private func saveUserId(_ userId: String) {
        TokenManager.shared.saveUserId(userId)
        UserDefaults.standard.removeObject(forKey: HandoffLoginNotice.storageKey)
        // 保留旧缓存，便于已安装旧版本的用户平滑迁移。
        UserDefaults.standard.set(userId, forKey: "currentUserId")
    }
}
