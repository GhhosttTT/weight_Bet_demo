import Foundation
import Network

struct OfflineCheckInEvent {
    let id: String
    let owner: String
    let plan: String
    let day: String?
    let weight: Double
    let note: String?
    let photo: String?
    let capturedAt: Date
    let state: String?
    var synced: Bool = false

    func samePayload(as other: OfflineCheckInEvent) -> Bool {
        return id == other.id && owner == other.owner && plan == other.plan &&
            day == other.day && weight == other.weight && note == other.note &&
            photo == other.photo && capturedAt == other.capturedAt
    }
}

struct OfflineCheckInReceipt: Decodable {
    let id: String
    let owner: String
    let plan: String
    let day: String
    enum CodingKeys: String, CodingKey {
        case id, owner = "user_id", plan = "plan_id", day = "check_in_date"
    }
    func matches(owner expectedOwner: String, plan expectedPlan: String, day expectedDay: String?) -> Bool {
        return !id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
            owner == expectedOwner && plan == expectedPlan && day == expectedDay
    }
    func matches(_ event: OfflineCheckInEvent) -> Bool {
        return matches(owner: event.owner, plan: event.plan, day: event.day)
    }
}

func confirmedOnlineCheckIn(status: Int?, raw: Data?, record: CheckIn?, owner: String, plan: String, day: String) -> CheckIn? {
    guard status == 201, let data = raw,
          let receipt = try? JSONDecoder().decode(OfflineCheckInReceipt.self, from: data),
          receipt.matches(owner: owner, plan: plan, day: day),
          let record = record, record.id == receipt.id, record.userId == owner, record.planId == plan else { return nil }
    return record
}

struct OfflineHistoryRow {
    let localId: String
    let planId: String
    let day: String?
    let recordedAt: Date
    let weight: Double
    let status: String
    let awaiting: Bool
}

struct OfflineHistorySnapshot {
    let identity: OnlineAuthIdentity?
    let rows: [OfflineHistoryRow]
}

func offlineHistoryRow(event: OfflineCheckInEvent, identity: OnlineAuthIdentity,
    active: (OnlineAuthIdentity, String)?) -> OfflineHistoryRow? {
    guard !identity.ownerId.isEmpty, event.owner == identity.ownerId,
          !event.synced || event.day == nil else { return nil }
    let status: String
    if event.day == nil { status = event.synced ? "原打卡日未知·旧本机记录（同步状态未核实）" : "原打卡日未知·待确认" }
    else if event.state == "syncing", active?.0 == identity, active?.1 == event.id { status = "上传中" }
    else if event.state == "pending" { status = "本机已保存·待同步" }
    else { status = "同步结果待确认" }
    return OfflineHistoryRow(localId: event.id, planId: event.plan, day: event.day, recordedAt: event.capturedAt,
        weight: event.weight, status: status, awaiting: !event.synced)
}

class OfflineSyncManager {
    static let historyChanged = Notification.Name("OfflineHistoryChanged")

    static let shared = OfflineSyncManager()
    private let coreDataManager = CoreDataManager.shared
    private let apiService = APIService.shared
    private let auth = AuthRepository.shared
    private let monitor = NWPathMonitor()
    private let queue = DispatchQueue(label: "com.weightlossbetting.offlineSync")
    private let networkLock = NSLock()
    private var online = false
    private let activeLock = NSLock()
    private var activeEvent: (OnlineAuthIdentity, String)?
    // Accessed solely on queue; automatic and manual requests share one gate.
    private var isSyncing = false
    private var pendingAutomatic: OnlineAuthIdentity?
    private var identityObserver: NSObjectProtocol?

    private init() {
        // This signal carries no credentials. Re-read the currently verified identity;
        // ordinary same-generation refresh does not produce this signal.
        identityObserver = NotificationCenter.default.addObserver(
            forName: AuthRepository.identityChanged, object: nil, queue: nil
        ) { [weak self] notification in
            guard let self = self, notification.userInfo?["loginConfirmed"] as? Bool == true,
                  let generation = notification.userInfo?["generation"] as? UUID,
                  let identity = self.auth.onlineSession()?.identity,
                  identity.generation == generation else { return }
            // Capture the verified generation, not whatever identity might exist
            // by the time the serial worker begins this request.
            self.queue.async { self.attemptStart(identity: identity, completion: nil) }
        }

        monitor.pathUpdateHandler = { [weak self] path in
            guard let self = self else { return }
            self.networkLock.lock()
            let changed = !self.online && path.status == .satisfied
            self.online = path.status == .satisfied
            self.networkLock.unlock()
            if changed { self.syncOfflineData() }
        }
        monitor.start(queue: queue)
    }

    deinit {
        if let observer = identityObserver { NotificationCenter.default.removeObserver(observer) }
        monitor.cancel()
    }

    func isNetworkAvailable() -> Bool {
        networkLock.lock(); defer { networkLock.unlock() }
        return online
    }

    func saveOfflineCheckIn(identity: OnlineAuthIdentity, planId: String, weight: Double,
        note: String?, photoUrl: String?, capturedAt: Date, checkInDay: String) -> String? {
        let event = OfflineCheckInEvent(id: UUID().uuidString, owner: identity.ownerId, plan: planId,
            day: checkInDay, weight: weight, note: note, photo: photoUrl, capturedAt: capturedAt, state: "pending")
        var saved = false
        guard auth.withCurrent(identity, action: { saved = coreDataManager.saveOfflineCheckIn(event) }),
              saved else { return nil }
        notifyHistoryChanged()
        if isNetworkAvailable() { syncOfflineData() }
        return event.id
    }

    func getPendingSyncCount() -> Int {
        guard let identity = auth.onlineSession()?.identity else { return 0 }
        var count = 0
        _ = auth.withCurrent(identity) { count = coreDataManager.getOfflineCheckIns(owner: identity.ownerId)?.filter { !$0.synced }.count ?? 0 }
        return count
    }

    func historySnapshot() -> OfflineHistorySnapshot {
        guard let identity = auth.onlineSession()?.identity else { return OfflineHistorySnapshot(identity: nil, rows: []) }
        var rows: [OfflineHistoryRow] = []
        guard auth.withCurrent(identity, action: {
            activeLock.lock(); let active = activeEvent; activeLock.unlock()
            rows = (coreDataManager.getOfflineCheckIns(owner: identity.ownerId) ?? []).compactMap {
                offlineHistoryRow(event: $0, identity: identity, active: active)
            }
        }) else { return OfflineHistorySnapshot(identity: nil, rows: []) }
        return OfflineHistorySnapshot(identity: identity, rows: rows)
    }

    private func notifyHistoryChanged() {
        DispatchQueue.main.async { NotificationCenter.default.post(name: Self.historyChanged, object: nil) }
    }
    private func setActive(_ active: (OnlineAuthIdentity, String)?) {
        activeLock.lock(); activeEvent = active; activeLock.unlock()
        notifyHistoryChanged()
    }

    func syncOfflineData() { startSync(completion: nil) }
    func forceSyncNow(completion: @escaping (Bool, Int, Int) -> Void) { startSync(completion: completion) }

    private func startSync(completion: ((Bool, Int, Int) -> Void)?) {
        guard let identity = auth.onlineSession()?.identity else { completion?(false, 0, 0); return }
        queue.async { self.attemptStart(identity: identity, completion: completion) }
    }

    // Invoked only on queue. Automatic edges may wait for the currently running
    // attempt; manual requests preserve the existing busy response.
    private func attemptStart(identity: OnlineAuthIdentity, completion: ((Bool, Int, Int) -> Void)?) {
        guard isNetworkAvailable(), auth.isCurrent(identity) else {
            DispatchQueue.main.async { completion?(false, 0, 0) }
            return
        }
        if isSyncing {
            if completion == nil { pendingAutomatic = identity }
            else { DispatchQueue.main.async { completion?(false, 0, 0) } }
            return
        }
        var rows: [OfflineCheckInEvent]?
        guard auth.withCurrent(identity, action: {
            rows = coreDataManager.getOfflineCheckIns(owner: identity.ownerId, uploadableOnly: true)
        }), let selected = rows else {
            DispatchQueue.main.async { completion?(false, 0, 0) }; return
        }
        isSyncing = true
        syncNext(selected[...], identity: identity, succeeded: 0, failed: 0, completion: completion)
    }

    private func finish(identity: OnlineAuthIdentity, succeeded: Int, failed: Int,
        completion: ((Bool, Int, Int) -> Void)?) {
        isSyncing = false
        let queued = pendingAutomatic
        pendingAutomatic = nil
        DispatchQueue.main.async {
            guard self.auth.withCurrent(identity, action: {
                let remaining = self.coreDataManager.getOfflineCheckIns(owner: identity.ownerId)?.filter { !$0.synced }.count
                NotificationCenter.default.post(name: NSNotification.Name("OfflineSyncCompleted"), object: nil,
                    userInfo: ["synced": succeeded, "failed": failed])
                if self.auth.isCurrent(identity) { completion?(remaining == 0 && failed == 0, succeeded, failed) }
            }) else { completion?(false, 0, 0); return }
        }
        // Consume at most the one explicitly queued automatic edge, never scan
        // repeatedly on completion or adopt a newer identity for this request.
        if let queued = queued, auth.isCurrent(queued), isNetworkAvailable() {
            attemptStart(identity: queued, completion: nil)
        }
    }

    private func syncNext(_ rows: ArraySlice<OfflineCheckInEvent>, identity: OnlineAuthIdentity,
        succeeded: Int, failed: Int, completion: ((Bool, Int, Int) -> Void)?) {
        guard auth.isCurrent(identity) else { finish(identity: identity, succeeded: 0, failed: 0, completion: completion); return }
        guard let event = rows.first else { finish(identity: identity, succeeded: succeeded, failed: failed, completion: completion); return }
        let rest = rows.dropFirst()
        var claimed = false
        if event.owner == identity.ownerId, event.day != nil, event.state == "pending" {
            _ = auth.withCurrent(identity) {
                claimed = coreDataManager.transitionOfflineCheckIn(event, from: "pending", to: "syncing")
            }
        }
        guard claimed else {
            queue.async { self.syncNext(rest, identity: identity, succeeded: succeeded, failed: failed + 1, completion: completion) }
            return
        }
        // No auth lock spans transport. A switch after claim leaves the persisted row for review.
        setActive((identity, event.id))
        apiService.uploadOfflineCheckIn(event, identity: identity) { receipt in
            self.queue.async {
                self.setActive(nil)
                var updated = false
                let confirmed = receipt?.matches(event) == true
                guard self.auth.withCurrent(identity, action: {
                    updated = self.coreDataManager.transitionOfflineCheckIn(event, from: "syncing", to: confirmed ? "synced" : "failed")
                }) else {
                    self.finish(identity: identity, succeeded: 0, failed: 0, completion: completion); return
                }
                self.notifyHistoryChanged()
                let ok = confirmed && updated
                self.syncNext(rest, identity: identity, succeeded: succeeded + (ok ? 1 : 0),
                    failed: failed + (ok ? 0 : 1), completion: completion)
            }
        }
    }
}
