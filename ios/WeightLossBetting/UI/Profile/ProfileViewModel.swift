import Foundation

class ProfileViewModel {
    private let authRepository = AuthRepository.shared
    private let userRepository = UserRepository.shared
    
    // MARK: - Load Profile
    
    func loadUserProfile(completion: @escaping (Result<User, Error>) -> Void) {
        guard let started = authRepository.onlineSession() else {
            completion(.failure(NSError(domain: "ProfileViewModel", code: -1, userInfo: [NSLocalizedDescriptionKey: "User not logged in"])))
            return
        }
        
        userRepository.getUserProfile(userId: started.identity.ownerId, forceRefresh: false) { result in
            guard self.authRepository.isCurrent(started.identity) else { completion(.failure(OnlineAuthSessionChanged())); return }
            completion(result)
        }
    }
    
    // MARK: - Logout
    
    func logout() {
        authRepository.logout()
    }

    func deleteAccount(completion: @escaping (Result<UUID, Error>) -> Void) {
        guard let started = authRepository.onlineSession() else {
            completion(.failure(NSError(domain: "ProfileViewModel", code: -1, userInfo: [NSLocalizedDescriptionKey: "用户未登录"])))
            return
        }
        userRepository.deleteUserAccount(userId: started.identity.ownerId) { [weak self] result in
            guard let self = self, self.authRepository.isCurrent(started.identity) else { return }
            switch result {
            case .success:
                guard let ticket = self.authRepository.logoutTicket(ifCurrent: started.identity) else { return }
                completion(.success(ticket))
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
}
