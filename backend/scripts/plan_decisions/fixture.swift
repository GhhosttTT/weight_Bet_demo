import Foundation
// identity
// models

class AuthRepository {
    static let shared = AuthRepository()
    var owner = "guest"
    var generation = UUID()
    func onlineSession() -> OnlineAuthCredentials? {
        OnlineAuthCredentials(identity: OnlineAuthIdentity(ownerId: owner, generation: generation),
                              accessToken: owner, refreshToken: "fixture")
    }
    func isCurrent(_ value: OnlineAuthIdentity) -> Bool { onlineSession()?.identity == value }
    func getCurrentUserId() -> String? { owner }
}

class CacheManager {
    static let shared = CacheManager()
    func cacheBettingPlan(_ p: BettingPlan) {}
    func getCachedBettingPlan(id: String) -> BettingPlan? { nil }
    func invalidateCache(for key: String) {}
}

class APIService {
    static let shared = APIService()
    let baseURL = CommandLine.arguments[1]+"/api"
    func getBettingPlan(planId: String, completion: @escaping (Result<BettingPlan,Error>) -> Void) {
        let pending = ["p10","p11"].contains(planId)
        let status = pending ? "pending" : planId == "p4" ? "active" : "waiting_double_check"
        let json = """
        {"id":"\(planId)","status":"\(status)",
        "creator_id":"owner","participant_id":\(pending ? "null" : "\"guest\""),"bet_amount":7.25,
        "start_date":1,"end_date":2,"created_at":0,"creator_initial_weight":80,
        "creator_target_weight":79,"creator_target_weight_loss":1}
        """
        completion(.success(try! JSONDecoder().decode(BettingPlan.self,from:Data(json.utf8))))
    }
    // service
}
extension BettingPlanRepository {
    func acceptBettingPlan(planId: String, parameters: [String: Any],
                           completion: @escaping (Result<BettingPlan,Error>) -> Void) { fatalError() }
}

func waitUntil(_ test: () -> Bool) {
    let until = Date().addingTimeInterval(6)
    while !test() {
        precondition(Date() < until)
        RunLoop.main.run(until: Date().addingTimeInterval(0.01))
    }
}

let cases: [(PlanDecision,String)] = [
    (.exit,"已生效"),(.cancel,"已解冻"),(.exit,"已变化"),
    (.abandon,"已放弃"),(.exit,"仍在等待"),(.exit,"已变化"),
    (.abandon,"已变化"),(.exit,"已退出等待"),(.exit,"请返回计划列表"),
    (.decline,"已拒绝"),(.revoke,"已撤销"),(.confirm,"已生效"),(.exit,"重新登录"),
    (.exit,"请返回计划列表")
]
for (offset,entry) in cases.enumerated() {
    let n = offset + 1
    AuthRepository.shared.owner = [2,11,12].contains(n) ? "owner" : n == 6 ? "outsider" : "guest"
    let vm = PlanDetailViewModel(planId:"p\(n)")
    var message: String?
    vm.onDecisionFinished = { message = $0 }
    vm.loadPlanDetail()
    waitUntil { vm.plan != nil }
    if n == 3 { AuthRepository.shared.generation = UUID() }
    vm.decide(entry.0,shown:vm.plan!)
    vm.decide(entry.0,shown:vm.plan!)
    waitUntil { message != nil }
    precondition(message!.contains(entry.1), "case \(n): \(message!)")
    if n == 1 { precondition(message!.contains("未接受")) }
    if n == 2 || n == 5 { precondition(message!.contains("未收到")) }
}

let queueDone = DispatchSemaphore(value: 0)
Task.detached {
    await verifyQueue()
    queueDone.signal()
}
precondition(queueDone.wait(timeout: .now() + 5) == .success)
