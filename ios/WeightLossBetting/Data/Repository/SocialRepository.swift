import Foundation
import Alamofire

// MARK: - Social Repository
class SocialRepository {
    private let apiService: APIService
    
    init(apiService: APIService = .shared) {
        self.apiService = apiService
    }
    
    // MARK: - Leaderboard
    
    func getWeightLossLeaderboard(limit: Int = 100, completion: @escaping (Result<[LeaderboardEntry], Error>) -> Void) {
        apiService.request(
            endpoint: "/leaderboard/weight-loss",
            method: .get,
            parameters: ["limit": limit],
            completion: completion
        )
    }
    
    func getCheckInStreakLeaderboard(limit: Int = 100, completion: @escaping (Result<[LeaderboardEntry], Error>) -> Void) {
        apiService.request(
            endpoint: "/leaderboard/check-in-streak",
            method: .get,
            parameters: ["limit": limit],
            completion: completion
        )
    }
    
    func getWinRateLeaderboard(limit: Int = 100, completion: @escaping (Result<[LeaderboardEntry], Error>) -> Void) {
        apiService.request(
            endpoint: "/leaderboard/win-rate",
            method: .get,
            parameters: ["limit": limit],
            completion: completion
        )
    }
    
    // MARK: - Comments
    
    func getComments(planId: String, completion: @escaping (Result<[Comment], Error>) -> Void) {
        apiService.getComments(planId: planId, completion: completion)
    }

    func postComment(planId: String, content: String, completion: @escaping (Result<Comment, Error>) -> Void) {
        apiService.postComment(planId: planId, content: content, completion: completion)
    }

    // MARK: - Encouragement
    
    func sendEncouragement(userId: String, completion: @escaping (Result<EncouragementResponse, Error>) -> Void) {
        apiService.request(
            endpoint: "/users/\(userId)/encourage",
            method: .post,
            parameters: nil,
            completion: completion
        )
    }
    
    // MARK: - Badges
    
    func getUserBadges(userId: String, completion: @escaping (Result<[Badge], Error>) -> Void) {
        apiService.request(
            endpoint: "/users/\(userId)/badges",
            method: .get,
            parameters: nil,
            completion: completion
        )
    }
}

// MARK: - Models





struct EncouragementResponse: Codable {
    let success: Bool
    let message: String
    let remainingCount: Int
    
    enum CodingKeys: String, CodingKey {
        case success, message
        case remainingCount = "remaining_count"
    }
}
