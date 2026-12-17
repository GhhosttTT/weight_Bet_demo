import Foundation

final class RecommendationRepository {
    static let shared = RecommendationRepository()

    private let apiService = APIService.shared
    private let cacheManager = RecommendationCacheManager.shared

    private init() {}

    func getRecommendation(useCache: Bool = true, completion: @escaping (Result<RecommendationResponse, Error>) -> Void) {
        fetch(useCache: useCache, loader: { self.apiService.getRecommendation(useCache: useCache, completion: $0) },
              completion: completion)
    }

    func refreshRecommendation(completion: @escaping (Result<RecommendationResponse, Error>) -> Void) {
        fetch(useCache: false, loader: { self.apiService.refreshRecommendation(completion: $0) },
              completion: completion)
    }

    func preloadRecommendation() {
        getRecommendation(useCache: false) { _ in }
    }

    private func fetch(
        useCache: Bool,
        loader: (@escaping (Result<RecommendationResponse, Error>) -> Void) -> Void,
        completion: @escaping (Result<RecommendationResponse, Error>) -> Void
    ) {
        guard let session = RecommendationCacheManager.currentSessionKey() else {
            completion(.failure(sessionChangedError))
            return
        }
        if useCache, let cached = cacheManager.getCachedRecommendation(session: session) {
            completion(.success(cached))
            return
        }
        loader { result in
            guard RecommendationCacheManager.currentSessionKey() == session else {
                completion(.failure(self.sessionChangedError))
                return
            }
            if case .success(let recommendation) = result {
                self.cacheManager.cacheRecommendation(recommendation, session: session)
            }
            completion(result)
        }
    }

    private var sessionChangedError: NSError {
        NSError(domain: "RecommendationRepository", code: 401,
                userInfo: [NSLocalizedDescriptionKey: "登录状态已变更，请重试"])
    }
}
