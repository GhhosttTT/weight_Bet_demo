import Foundation
import Alamofire

final class AuthInterceptor: RequestInterceptor, EventMonitor, @unchecked Sendable {
    let queue = DispatchQueue(label: "com.weightloss.betting.authMonitor")
    private let authRepository = AuthRepository.shared
    private let stateLock = NSLock()
    private enum Binding { case anonymous; case session(OnlineAuthIdentity) }
    private var bindings: [UUID: Binding] = [:]
    private typealias Waiter = (Result<AuthResponse, Error>) -> Void
    private var refreshWaiters: [OnlineAuthIdentity: [Waiter]] = [:]

    func adapt(_ urlRequest: URLRequest, for session: Session, completion: @escaping (Result<URLRequest, Error>) -> Void) {
        // The configured composite uses the requestID-aware overload.
        if isPublicAuthRequest(urlRequest.url?.path) { completion(.success(urlRequest)) }
        else { completion(.failure(OnlineAuthSessionChanged())) }
    }

    func adapt(_ urlRequest: URLRequest, using state: RequestAdapterState,
               completion: @escaping (Result<URLRequest, Error>) -> Void) {
        if isPublicAuthRequest(urlRequest.url?.path) {
            completion(.success(urlRequest)); return
        }
        let current = authRepository.onlineSession()
        stateLock.lock()
        let binding = bindings[state.requestID] ?? current.map { .session($0.identity) } ?? .anonymous
        bindings[state.requestID] = binding
        stateLock.unlock()
        var request = urlRequest
        switch binding {
        case .anonymous:
            request.setValue(nil, forHTTPHeaderField: "Authorization")
        case .session(let identity):
            guard let current = current, current.identity == identity, authRepository.isCurrent(identity) else {
                completion(.failure(OnlineAuthSessionChanged())); return
            }
            request.setValue("Bearer " + current.accessToken, forHTTPHeaderField: "Authorization")
        }
        completion(.success(request))
    }

    func requestDidFinish(_ request: Request) {
        stateLock.lock(); bindings.removeValue(forKey: request.id); stateLock.unlock()
    }

    func retry(_ request: Request, for session: Session, dueTo error: Error, completion: @escaping (RetryResult) -> Void) {
        guard (request.task?.response as? HTTPURLResponse)?.statusCode == 401,
              !isPublicAuthRequest(request.request?.url?.path) else {
            completion(.doNotRetryWithError(error)); return
        }
        stateLock.lock(); let bound = bindings[request.id]; stateLock.unlock()
        guard case .session(let identity)? = bound, let started = authRepository.onlineSession(),
              started.identity == identity else {
            completion(.doNotRetryWithError(OnlineAuthSessionChanged())); return
        }
        if let sent = request.request?.value(forHTTPHeaderField: "Authorization"),
           sent != "Bearer " + started.accessToken {
            completion(.retry); return
        }
        refreshSerialized(started) { result in
            guard self.authRepository.isCurrent(identity) else {
                completion(.doNotRetryWithError(OnlineAuthSessionChanged())); return
            }
            switch result {
            case .success:
                completion(.retry)
            case .failure(let failure):
                if !(failure is OnlineAuthSessionChanged) {
                    self.authRepository.logout(ifCurrent: identity, refresh: started, notifyExpired: true)
                }
                completion(.doNotRetryWithError(failure))
            }
        }
    }

    private func refreshSerialized(_ started: OnlineAuthCredentials, completion: @escaping Waiter) {
        stateLock.lock()
        if refreshWaiters[started.identity] != nil {
            refreshWaiters[started.identity]?.append(completion)
            stateLock.unlock()
            return
        }
        refreshWaiters[started.identity] = [completion]
        stateLock.unlock()
        authRepository.refreshToken(started: started) { [weak self] result in
            guard let self = self else { return }
            self.stateLock.lock()
            let waiters = self.refreshWaiters.removeValue(forKey: started.identity) ?? []
            self.stateLock.unlock()
            waiters.forEach { $0(result) }
        }
    }

    private func isPublicAuthRequest(_ path: String?) -> Bool {
        guard let path = path else { return false }
        return ["/api/auth/login", "/api/auth/register", "/api/auth/google", "/api/auth/refresh",
                "/api/auth/logout", "/api/auth/handoff/redeem"].contains(path)
    }
}
