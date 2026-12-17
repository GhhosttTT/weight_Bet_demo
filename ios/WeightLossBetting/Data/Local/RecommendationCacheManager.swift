import CryptoKit
import Foundation

final class RecommendationCacheManager {
    static let shared = RecommendationCacheManager()

    private let lock = NSLock()
    private var entry: (session: String, data: RecommendationResponse, time: TimeInterval)?
    private let maxCacheAge: TimeInterval = 3600

    private init() {
        UserDefaults.standard.removeObject(forKey: "cached_recommendation")
        UserDefaults.standard.removeObject(forKey: "cached_recommendation_timestamp")
    }

    static func currentSessionKey() -> String? {
        guard let token = KeychainManager.shared.getAccessToken(), !token.isEmpty else { return nil }
        return SHA256.hash(data: Data(token.utf8)).description
    }

    func cacheRecommendation(_ recommendation: RecommendationResponse, session: String) {
        lock.lock()
        defer { lock.unlock() }
        entry = (session, recommendation, ProcessInfo.processInfo.systemUptime)
    }

    func getCachedRecommendation(session: String) -> RecommendationResponse? {
        lock.lock()
        defer { lock.unlock() }
        guard let entry = entry, entry.session == session,
              ProcessInfo.processInfo.systemUptime - entry.time < maxCacheAge else { return nil }
        return entry.data
    }
}
