import Foundation

class AuthRepository {
    static let shared = AuthRepository()
    static let identityChanged = Notification.Name("OnlineAuthIdentityChanged")
    
    private lazy var apiService = APIService.shared // 懒加载，打破循环依赖
    private lazy var cacheManager = CacheManager.shared // 懒加载，打破循环依赖
    private let keychainManager = KeychainManager.shared
    private let sessionLock = NSRecursiveLock()
    private var generation = UUID()
    private var loginAttempt = UUID()
    
    private init() {}
    
    // MARK: - Authentication
    
    func login(email: String, password: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let attempt = beginLogin()
        apiService.login(email: email, password: password) { [weak self] result in
            guard let self = self, self.isAttemptCurrent(attempt) else { completion(.failure(OnlineAuthSessionChanged())); return }
            switch result {
            case .success(let authResponse):
                guard self.installLogin(authResponse, attempt: attempt) else {
                    completion(.failure(OnlineAuthSessionChanged())); return
                }
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                print("❌ [AuthRepository] Login failed: \(error.localizedDescription)")
                completion(.failure(error))
            }
        }
    }

    func redeemHandoff(code: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let attempt = beginLogin()
        apiService.redeemHandoff(code: code) { [weak self] result in
            guard let self = self, self.isAttemptCurrent(attempt) else { completion(.failure(OnlineAuthSessionChanged())); return }
            if case .success(let response) = result {
                guard self.installLogin(response, attempt: attempt, clearGrowth: ["growth_handoff_code"]) else {
                    completion(.failure(OnlineAuthSessionChanged())); return
                }
            }
            completion(result)
        }
    }
    
    func register(email: String, password: String, nickname: String, gender: Gender, age: Int, height: Double, currentWeight: Double, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let attempt = beginLogin()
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
            guard let self = self, self.isAttemptCurrent(attempt) else { completion(.failure(OnlineAuthSessionChanged())); return }
            switch result {
            case .success(let authResponse):
                guard self.installLogin(authResponse, attempt: attempt,
                    clearGrowth: ["growth_referral_code", "growth_source", "growth_campaign"]) else {
                    completion(.failure(OnlineAuthSessionChanged())); return
                }
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func googleLogin(idToken: String, nonce: String, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let attempt = beginLogin()
        apiService.googleLogin(idToken: idToken, nonce: nonce, referralCode: referralCode, growthSource: growthSource, growthCampaign: growthCampaign) { [weak self] result in
            guard let self = self, self.isAttemptCurrent(attempt) else { completion(.failure(OnlineAuthSessionChanged())); return }
            switch result {
            case .success(let authResponse):
                guard self.installLogin(authResponse, attempt: attempt,
                    clearGrowth: ["growth_referral_code", "growth_source", "growth_campaign"]) else {
                    completion(.failure(OnlineAuthSessionChanged())); return
                }
                
                print("   - User created locally (CoreData caching skipped)")
                
                completion(.success(authResponse))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    private func beginLogin() -> UUID {
        sessionLock.lock(); defer { sessionLock.unlock() }
        loginAttempt = UUID()
        return loginAttempt
    }

    private func isAttemptCurrent(_ attempt: UUID) -> Bool {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return loginAttempt == attempt
    }

    private func installLogin(_ response: AuthResponse, attempt: UUID, clearGrowth: [String] = []) -> Bool {
        sessionLock.lock(); defer { sessionLock.unlock() }
        guard loginAttempt == attempt, !response.userId.isEmpty,
              !response.accessToken.isEmpty, !response.refreshToken.isEmpty else { return false }
        generation = UUID()
        keychainManager.saveAccessToken(response.accessToken)
        keychainManager.saveRefreshToken(response.refreshToken)
        saveUserId(response.userId)
        guard let saved = onlineSessionLocked(),
              saved.identity.ownerId == response.userId,
              saved.accessToken == response.accessToken, saved.refreshToken == response.refreshToken else {
            // Existing UI must still discard the old generation after a failed install.
            notifyIdentityChanged()
            return false
        }
        clearGrowth.forEach { UserDefaults.standard.removeObject(forKey: $0) }
        // Only a confirmed installation carries the nonsecret generation marker.
        notifyIdentityChanged(confirmedGeneration: saved.identity.generation)
        return true
    }

    private func onlineSessionLocked() -> OnlineAuthCredentials? {
        guard let owner = getCurrentUserId(), !owner.isEmpty,
              let access = keychainManager.getAccessToken(), !access.isEmpty,
              let refresh = keychainManager.getRefreshToken(), !refresh.isEmpty else { return nil }
        return OnlineAuthCredentials(identity: OnlineAuthIdentity(ownerId: owner, generation: generation),
                                     accessToken: access, refreshToken: refresh)
    }

    func onlineSession() -> OnlineAuthCredentials? {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return onlineSessionLocked()
    }

    func isCurrent(_ identity: OnlineAuthIdentity) -> Bool { onlineSession()?.identity == identity }

    @discardableResult
    func withCurrent(_ identity: OnlineAuthIdentity, action: () -> Void) -> Bool {
        sessionLock.lock(); defer { sessionLock.unlock() }
        guard onlineSessionLocked()?.identity == identity else { return false }
        action()
        return true
    }

    private func refreshStillCurrent(_ started: OnlineAuthCredentials) -> Bool {
        return onlineSession().map { started.matchesRefresh(current: $0) } ?? false
    }

    private func storeRefresh(_ response: AuthResponse, started: OnlineAuthCredentials) -> Bool {
        sessionLock.lock(); defer { sessionLock.unlock() }
        guard let current = onlineSessionLocked(), started.matchesRefresh(current: current),
              response.userId == started.identity.ownerId, !response.accessToken.isEmpty,
              !response.refreshToken.isEmpty else { return false }
        keychainManager.saveAccessToken(response.accessToken)
        keychainManager.saveRefreshToken(response.refreshToken)
        guard let saved = onlineSessionLocked(), saved.identity == started.identity,
              saved.accessToken == response.accessToken, saved.refreshToken == response.refreshToken else { return false }
        return true
    }

    func refreshToken(started: OnlineAuthCredentials, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        guard refreshStillCurrent(started) else { completion(.failure(OnlineAuthSessionChanged())); return }
        apiService.refreshToken(refreshToken: started.refreshToken) { [weak self] result in
            guard let self = self else { completion(.failure(OnlineAuthSessionChanged())); return }
            switch result {
            case .success(let response):
                guard self.storeRefresh(response, started: started) else {
                    completion(.failure(OnlineAuthSessionChanged())); return
                }
                // Complete credential waiters before the auxiliary profile GET.
                // Its own 401 must not wait on the credential refresh that started it.
                completion(.success(response))
                guard self.isCurrent(started.identity) else { return }
                UserRepository.shared.getUserProfile(userId: response.userId, forceRefresh: true) { [weak self] profile in
                    guard let self = self, case .success(let user) = profile, user.id == started.identity.ownerId else { return }
                    self.withCurrent(started.identity) { self.cacheManager.cacheUser(user) }
                }
            case .failure(let error):
                completion(.failure(self.refreshStillCurrent(started) ? error : OnlineAuthSessionChanged()))
            }
        }
    }

    func isLoggedOutGeneration(_ ticket: UUID) -> Bool {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return generation == ticket && keychainManager.getAccessToken() == nil
    }

    @discardableResult
    func logout(ifCurrent identity: OnlineAuthIdentity? = nil, refresh: OnlineAuthCredentials? = nil, notifyExpired: Bool = false) -> Bool {
        return logoutTicket(ifCurrent: identity, refresh: refresh, notifyExpired: notifyExpired) != nil
    }

    @discardableResult
    func logoutTicket(ifCurrent identity: OnlineAuthIdentity? = nil, refresh: OnlineAuthCredentials? = nil, notifyExpired: Bool = false) -> UUID? {
        sessionLock.lock()
        if let identity = identity, onlineSessionLocked()?.identity != identity {
            sessionLock.unlock(); return nil
        }
        if let refresh = refresh, onlineSessionLocked().map({ refresh.matchesRefresh(current: $0) }) != true {
            sessionLock.unlock(); return nil
        }
        let endedRefresh = keychainManager.getRefreshToken()
        generation = UUID()
        let ticket = generation
        if refresh == nil { loginAttempt = UUID() }
        keychainManager.deleteAccessToken()
        keychainManager.deleteRefreshToken()
        TokenManager.shared.clearUserId()
        TokenManager.shared.clearPendingCharge()
        UserDefaults.standard.removeObject(forKey: "currentUserId")
        cacheManager.invalidateAllCache()
        if notifyExpired { NotificationCenter.default.post(name: NSNotification.Name("UserSessionExpired"), object: nil, userInfo: ["generation": ticket]) }
        sessionLock.unlock()
        notifyIdentityChanged()
        if let endedRefresh = endedRefresh { apiService.logout(refreshToken: endedRefresh) { _ in } }
        return ticket
    }

    private func notifyIdentityChanged(confirmedGeneration: UUID? = nil) {
        DispatchQueue.main.async {
            if let generation = confirmedGeneration {
                NotificationCenter.default.post(name: Self.identityChanged, object: nil,
                    userInfo: ["loginConfirmed": true, "generation": generation])
            } else {
                NotificationCenter.default.post(name: Self.identityChanged, object: nil)
            }
        }
    }

    // MARK: - Token Management
    
    func getAccessToken() -> String? {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return keychainManager.getAccessToken()
    }
    
    func getRefreshToken() -> String? {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return keychainManager.getRefreshToken()
    }
    
    func isLoggedIn() -> Bool {
        return getAccessToken() != nil
    }
    
    func getCurrentUserId() -> String? {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return TokenManager.shared.getUserId()
            ?? UserDefaults.standard.string(forKey: "currentUserId")
    }

    private func saveUserId(_ userId: String) {
        TokenManager.shared.saveUserId(userId)
        // 保留旧缓存，便于已安装旧版本的用户平滑迁移。
        UserDefaults.standard.set(userId, forKey: "currentUserId")
    }
}


struct OnlineAuthIdentity: Hashable {
    let ownerId: String
    let generation: UUID
}
struct OnlineAuthCredentials {
    let identity: OnlineAuthIdentity
    let accessToken: String
    let refreshToken: String
    func matchesRefresh(current: OnlineAuthCredentials) -> Bool {
        current.identity == identity && current.refreshToken == refreshToken
    }
}
struct OnlineAuthSessionChanged: LocalizedError {
    var errorDescription: String? { "登录会话已变更，请重试" }
}
