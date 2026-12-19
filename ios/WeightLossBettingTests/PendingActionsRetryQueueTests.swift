import XCTest
@testable import WeightLossBetting

final class PendingActionsRetryQueueTests: XCTestCase {

    override func setUp() {
        super.setUp()
        // Clear stored queue
        UserDefaults.standard.removeObject(forKey: "pending_network_actions_queue")
    }

    override func tearDown() {
        UserDefaults.standard.removeObject(forKey: "pending_network_actions_queue")
        super.tearDown()
    }

    func testAddAndPersistAction() async throws {
        let action = PendingNetworkAction(id: "inv123", type: .markSeen, parameters: ["userId": "user_b"], attempt: 0, createdAt: Date())
        await PendingActionsRetryQueue.shared.remove(id: action.id, type: action.type)
        await PendingActionsRetryQueue.shared.add(action: action)
        
        // Give it a moment to persist
        try await Task.sleep(nanoseconds: 100_000_000)

        // The queue now persists in its Core Data store rather than UserDefaults.
        let arr = await PendingActionsCoreStore.shared.fetchPendingNetworkActions()
        XCTAssertEqual(arr.count, 1)
        XCTAssertEqual(arr.first?.id, "inv123")
        XCTAssertEqual(arr.first?.type, .markSeen)
        XCTAssertEqual(arr.first?.parameters?["userId"], "user_b")

        await PendingActionsRetryQueue.shared.remove(id: action.id, type: action.type)
    }
}

