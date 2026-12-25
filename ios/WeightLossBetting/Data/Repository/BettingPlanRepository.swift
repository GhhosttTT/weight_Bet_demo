import Foundation

class BettingPlanRepository {
    static let shared = BettingPlanRepository()
    
    private let apiService = APIService.shared
    private let cacheManager = CacheManager.shared
    
    private init() {}
    
    // MARK: - Betting Plans
    
    func createBettingPlan(parameters: [String: Any], completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        apiService.createBettingPlan(parameters: parameters) { [weak self] result in
            switch result {
            case .success(let plan):
                // Cache the new plan
                self?.cacheManager.cacheBettingPlan(plan)
                completion(.success(plan))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func getBettingPlan(planId: String, forceRefresh: Bool = false, completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        // Try cache first if not forcing refresh
        if !forceRefresh, let cachedPlan = cacheManager.getCachedBettingPlan(id: planId) {
            completion(.success(cachedPlan))
            return
        }
        
        // Fetch from API
        apiService.getBettingPlan(planId: planId) { [weak self] result in
            switch result {
            case .success(let plan):
                // Cache the result
                self?.cacheManager.cacheBettingPlan(plan)
                completion(.success(plan))
                
            case .failure(let error):
                // A forced refresh must not re-enable actions from a stale snapshot.
                if !forceRefresh, let cachedPlan = self?.cacheManager.getCachedBettingPlan(id: planId) {
                    completion(.success(cachedPlan))
                } else {
                    completion(.failure(error))
                }
            }
        }
    }
    
    func getUserBettingPlans(userId: String, status: String? = nil, forceRefresh: Bool = false, completion: @escaping (Result<[BettingPlan], Error>) -> Void) {
        // Try cache first if not forcing refresh
        if !forceRefresh, let cachedPlans = cacheManager.getCachedBettingPlans(userId: userId) {
            let filteredPlans = status != nil ? cachedPlans.filter { $0.status.rawValue == status } : cachedPlans
            completion(.success(filteredPlans))
            return
        }
        
        // Fetch from API
        apiService.getUserBettingPlans(userId: userId, status: status) { [weak self] result in
            switch result {
            case .success(let plans):
                // Cache the results
                self?.cacheManager.cacheBettingPlans(plans, userId: userId)
                completion(.success(plans))
                
            case .failure(let error):
                // If API fails, try to return cached data
                if let cachedPlans = self?.cacheManager.getCachedBettingPlans(userId: userId) {
                    let filteredPlans = status != nil ? cachedPlans.filter { $0.status.rawValue == status } : cachedPlans
                    completion(.success(filteredPlans))
                } else {
                    completion(.failure(error))
                }
            }
        }
    }
    
    func acceptBettingPlan(planId: String, parameters: [String: Any], completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        apiService.acceptBettingPlan(planId: planId, parameters: parameters) { [weak self] result in
            switch result {
            case .success(let plan):
                // Update cache
                self?.cacheManager.cacheBettingPlan(plan)
                completion(.success(plan))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func decide(planId: String, action: PlanDecision, identity: OnlineAuthIdentity,
                completion: @escaping (Int?, PlanProgressResponse?) -> Void) {
        apiService.decide(planId: planId, action: action, identity: identity) { [weak self] code, progress in
            DispatchQueue.main.async {
                self?.cacheManager.invalidateCache(for: "plan_\(planId)")
                completion(code, progress)
            }
        }
    }
    func inviteParticipant(planId: String, inviteeEmail: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        apiService.inviteParticipant(planId: planId, inviteeEmail: inviteeEmail) { result in
            switch result {
            case .success(let invitation):
                completion(.success(invitation))
                
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }
    
    func getInvitations(status: String? = nil, completion: @escaping (Result<[Invitation], Error>) -> Void) {
        apiService.getInvitations(status: status, completion: completion)
    }
    
    func getInvitationDetails(invitationId: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        apiService.getInvitationDetails(invitationId: invitationId, completion: completion)
    }
    
    func markInvitationViewed(invitationId: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        apiService.markInvitationViewed(invitationId: invitationId, completion: completion)
    }
    
}
