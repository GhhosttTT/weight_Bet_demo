import Foundation

class CheckInHistoryViewModel {
    private let repository = CheckInRepository.shared
    private let auth = AuthRepository.shared
    private var plan: String?
    private var requestedUser: String?
    private var localOnly = false
    private var serial = UUID()
    private(set) var identity: OnlineAuthIdentity?
    private(set) var checkIns: [CheckIn] = []
    private(set) var localRows: [OfflineHistoryRow] = []
    private(set) var loading = false
    private(set) var error: String?
    var onChanged: (() -> Void)?

    func open(planId: String?, userId: String?, localOnly: Bool) {
        self.plan = planId; requestedUser = userId; self.localOnly = localOnly
        serial = UUID(); identity = nil; checkIns = []; localRows = []; error = nil; loading = false
        refreshLocal()
        if !localOnly { reload() }
    }

    func refreshLocal() {
        let snapshot = repository.historySnapshot()
        let current = snapshot.identity.flatMap { auth.isCurrent($0) ? $0 : nil }
        if current != identity {
            serial = UUID(); checkIns = []; error = nil; loading = false
            identity = current
        }
        if let current = current, requestedUser == nil || requestedUser == current.ownerId {
            localRows = snapshot.rows.filter { localOnly || $0.planId == plan }
        } else { localRows = [] }
        onChanged?()
    }

    func reload() {
        refreshLocal()
        guard !localOnly, let identity = identity, let planId = plan, auth.isCurrent(identity) else { return }
        let owner = requestedUser ?? identity.ownerId
        let version = UUID(); serial = version; loading = true; error = nil; onChanged?()
        repository.getCheckInHistory(planId: planId, userId: owner, forceRefresh: true, requireServerResponse: true) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self, self.auth.isCurrent(identity), self.identity == identity,
                      self.serial == version, self.plan == planId else { return }
                self.loading = false
                switch result {
                case .success(let records):
                    self.checkIns = records.filter { $0.userId == owner && $0.planId == planId }.sorted { $0.checkInDate > $1.checkInDate }
                    self.error = nil
                case .failure(let error): self.error = error.localizedDescription
                }
                self.onChanged?()
            }
        }
    }
}
