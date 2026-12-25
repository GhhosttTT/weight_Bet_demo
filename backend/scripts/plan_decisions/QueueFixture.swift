import Foundation

enum SeenResult { case success, failure(Error), loading }
protocol PendingActionsRepositoryProtocol {
    func markInvitationSeen(invitationId: String, userId: String?) async -> SeenResult
}
final class PendingActionsRepository: PendingActionsRepositoryProtocol {
    var seen: [String] = []
    func markInvitationSeen(invitationId: String, userId: String?) async -> SeenResult {
        seen.append(invitationId)
        return .success
    }
}

actor PendingActionsCoreStore {
    static let shared = PendingActionsCoreStore()
    var entries: [PendingNetworkAction] = []
    func migrateFromUserDefaults(oldQueueKey: String, oldSeenKey: String) {}
    func addPendingNetworkAction(_ action: PendingNetworkAction) { entries.append(action) }
    func fetchPendingNetworkActions() -> [PendingNetworkAction] { entries }
    func removePendingNetworkAction(id: String, type: PendingActionType) {
        entries.removeAll { $0.id == id && $0.type == type }
    }
    func updateAttempt(for id: String, type: PendingActionType, attempt: Int) { fatalError() }
}

func verifyQueue() async {
    let repo = PendingActionsRepository()
    let queue = PendingActionsRetryQueue(repository: repo)
    let store = PendingActionsCoreStore.shared
    let legacy = PendingNetworkAction(id: "old", type: .doubleCheck, attempt: 2, createdAt: Date())
    await queue.add(action: legacy)
    let newEntries = await store.fetchPendingNetworkActions()
    precondition(newEntries.isEmpty)
    await store.addPendingNetworkAction(legacy)
    await queue.add(action: PendingNetworkAction(id: "seen", type: .markSeen, attempt: 0, createdAt: Date()))
    await queue.processQueue()
    await queue.processQueue()
    let remaining = await store.fetchPendingNetworkActions()
    precondition(remaining.isEmpty && repo.seen == ["seen"])
    print("PASS legacy double-check discarded and mark-seen delivered once")
}
