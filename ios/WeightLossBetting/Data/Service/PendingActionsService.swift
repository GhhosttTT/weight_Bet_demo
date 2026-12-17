import Foundation
import UIKit

extension Notification.Name {
    static let pendingActionsSessionDidEnd = Notification.Name("PendingActionsSessionDidEnd")
}

@MainActor
final class PendingActionsService: NSObject, UIAdaptivePresentationControllerDelegate {
    static let shared = PendingActionsService()
    private override init() {
        super.init()
        sessionObserver = NotificationCenter.default.addObserver(
            forName: .pendingActionsSessionDidEnd, object: nil, queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.discardStaleSession()
            }
        }
    }

    private var sessionObserver: NSObjectProtocol?

    private struct PresentationSession: Equatable {
        let userID: String
        let rootID: ObjectIdentifier
    }

    private var session: PresentationSession?
    private var fetchID: UUID?
    private weak var presentedSettlement: UINavigationController?
    private var settlementDismissalGeneration = UUID()
    private var latestSettlementDismissal: (planID: String, until: TimeInterval)?

    private lazy var repository = PendingActionsRepository()
    private let maxRetryCount = 3
    private let userDefaultsKey = "seen_pending_invitations"
    
    // 防止重复弹窗的标志
    private var isShowingInviteModal = false
    private var shownInviteIDs: Set<String> = []
    private var isShowingDoubleCheckModal = false
    func presentationControllerDidDismiss(_ presentationController: UIPresentationController) {
        guard let navigationController = presentationController.presentedViewController as? UINavigationController,
              let vc = navigationController.viewControllers.first as? SettlementViewController else { return }
        finishSettlementPresentation(navigationController, planID: vc.reminderPlanID)
    }

    // MARK: - Public
    func checkAndHandlePendingActions() {
        discardStaleSession()
        guard let current = currentSession(), fetchID == nil else { return }
        session = current
        let id = UUID()
        fetchID = id
        let dismissalGeneration = settlementDismissalGeneration
        Task {
            defer { if fetchID == id { fetchID = nil } }
            let result = await repository.fetchPendingActions()
            guard isCurrent(current), fetchID == id else { return }
            switch result {
            case .success(let data):
                await handlePendingActions(data, session: current, dismissalGeneration: dismissalGeneration)
            case .failure(let error):
                print("⚠️ Failed to fetch pending actions: \(error)")
            case .loading:
                break
            }
        }
    }

    private func currentSession() -> PresentationSession? {
        guard let userID = AuthRepository.shared.getCurrentUserId(),
              let root = rootViewController() else { return nil }
        return PresentationSession(userID: userID, rootID: ObjectIdentifier(root))
    }

    private func isCurrent(_ expected: PresentationSession) -> Bool {
        session == expected && currentSession() == expected
    }

    private func discardStaleSession() {
        guard session != currentSession() else { return }
        session = nil
        fetchID = nil
        presentedSettlement = nil
        settlementDismissalGeneration = UUID()
        latestSettlementDismissal = nil
        isShowingInviteModal = false
        shownInviteIDs.removeAll()
        isShowingDoubleCheckModal = false
    }

    // MARK: - Internal flow
    private func handlePendingActions(
        _ response: PendingActionsResponse,
        session expected: PresentationSession,
        dismissalGeneration: UUID
    ) async {
        guard isCurrent(expected), !isShowingInviteModal, !isShowingDoubleCheckModal else { return }
        // Handle invitations first - 与安卓端对齐，不检查 isFirstTime
        if let invitations = response.invitations, invitations.count > 0, !isShowingInviteModal {
            for invite in invitations where !shownInviteIDs.contains(invite.id) {
                // 只检查本地是否已显示过
                if await hasLocallySeen(invitationId: invite.id) {
                    continue
                }

                guard isCurrent(expected) else { return }
                await presentInviteModal(invite, session: expected)
                // Return after presenting one item. A fixed delay does not tell us
                // whether the modal has closed or its destination finished opening.
                return
            }
        }

        // Handle double checks
        if let doubleChecks = response.doubleChecks, doubleChecks.count > 0, !isShowingDoubleCheckModal {
            // 获取当前登录用户 ID
            guard let currentUserId = AuthRepository.shared.getCurrentUserId() else { return }
            
            for dc in doubleChecks where (dc.isPending ?? false) {
                // 二次确认仅推送给计划创建者，initiatorId 是接受计划的参与者，所以当前用户不是 initiatorId 才弹窗
                guard dc.initiatorId != currentUserId else { continue }
                
                // 检查本地是否已显示过
                let seenId = "double_check_\(dc.planId)"
                if await hasLocallySeen(invitationId: seenId) {
                    continue
                }
                
                guard isCurrent(expected) else { return }
                await presentDoubleCheckModal(dc, session: expected)
                // Return after presenting one item. A fixed delay does not tell us
                // whether the modal has closed or its destination finished opening.
                return
            }
        }
        
        guard isCurrent(expected), presentedSettlement == nil,
              !isShowingInviteModal, !isShowingDoubleCheckModal,
              dismissalGeneration == settlementDismissalGeneration else { return }
        if let settlement = response.settlements?.first(where: {
            ($0.isPending ?? true) && !wasJustDismissed(planID: $0.planId)
        }) {
            presentSettlementModal(settlement, session: expected)
        }
    }

    // MARK: - Modals
    private func presentInviteModal(_ invite: InvitationItem, session expected: PresentationSession) async {
        // 设置标志防止重复弹窗
        isShowingInviteModal = true
        shownInviteIDs.insert(invite.id)

        await MainActor.run {
            guard isCurrent(expected) else { return }
            guard let top = topViewController() else { 
                isShowingInviteModal = false
                shownInviteIDs.remove(invite.id)
                return 
            }
            let vc = OneTimeInviteModalViewController(invitation: invite)
            vc.onDisplayed = { [weak self] in
                // Mark locally to avoid re-show until mark-seen confirmed
                Task {
                    await self?.markLocallySeen(invitationId: invite.id)
                }
            }
            vc.onDismiss = { [weak self] success in
                guard let self = self, self.isCurrent(expected) else { return }
                // 重置标志
                self.isShowingInviteModal = false
                if success {
                    Task {
                        await self.markInvitationSeenWithRetry(invitationId: invite.id)
                    }
                } else {
                    self.shownInviteIDs.remove(invite.id)
                    // Allow future fetch to show again; remove local mark
                    Task {
                        await self.clearLocalSeen(invitationId: invite.id)
                    }
                }
            }

            top.present(vc, animated: true, completion: nil)
        }
    }

    private func presentDoubleCheckModal(_ dc: DoubleCheckItem, session expected: PresentationSession) async {
        let seenId = "double_check_\(dc.planId)"
            
        // 设置标志防止重复弹窗
        isShowingDoubleCheckModal = true
            
        await MainActor.run {
            guard isCurrent(expected) else { return }
            guard let top = topViewController() else {
                isShowingDoubleCheckModal = false
                return
            }
            let vc = DoubleCheckModalViewController(item: dc)
            
            // 弹窗显示后立即标记为已查看，防止重复弹出
            vc.onDisplayed = {
                Task {
                    await self.markLocallySeen(invitationId: seenId)
                }
            }
            
            vc.onDismiss = { [weak self] viewed in
                guard let self = self, self.isCurrent(expected) else { return }
                // 重置标志
                self.isShowingDoubleCheckModal = false
                Task {
                    if viewed {
                        // 用户点击了查看，永久标记为已处理
                        await self.persistFinalSeen(invitationId: seenId)
                    } else {
                        // 用户点击了稍后再看，保留本地标记，不再弹出
                        // 符合需求：点击稍后再看下次进入 APP 不重复弹出
                    }
                }
            }
    
            top.present(vc, animated: true, completion: nil)
        }
    }
    
    private func wasJustDismissed(planID: String) -> Bool {
        guard let latestSettlementDismissal else { return false }
        return latestSettlementDismissal.planID == planID &&
            ProcessInfo.processInfo.systemUptime < latestSettlementDismissal.until
    }

    private func finishSettlementPresentation(_ controller: UINavigationController, planID: String) {
        guard presentedSettlement === controller,
              let session, isCurrent(session) else { return }
        presentedSettlement = nil
        settlementDismissalGeneration = UUID()
        // Do not reopen from a check already in progress as the user closes the sheet.
        latestSettlementDismissal = (planID, ProcessInfo.processInfo.systemUptime + 2)
    }

    private func presentSettlementModal(_ settlement: SettlementItem, session expected: PresentationSession) {
        guard isCurrent(expected), presentedSettlement == nil,
              let top = topViewController(), !top.isBeingDismissed else { return }
        let vc = SettlementViewController(
            planId: settlement.planId,
            opponentName: "对手",
            planTitle: "对赌计划"
        )
        let navigationController = UINavigationController(rootViewController: vc)
        navigationController.modalPresentationStyle = .pageSheet
        presentedSettlement = navigationController
        vc.onReminderDismissed = { [weak self, weak navigationController] in
            guard let navigationController else { return }
            self?.finishSettlementPresentation(navigationController, planID: settlement.planId)
        }
        navigationController.presentationController?.delegate = self
        top.present(navigationController, animated: true) { [weak self, weak navigationController] in
            guard let self, let navigationController,
                  self.isCurrent(expected), self.presentedSettlement === navigationController else { return }
            navigationController.presentationController?.delegate = self
        }
    }

    // MARK: - Network with retry
    private func markInvitationSeenWithRetry(invitationId: String, attempt: Int = 1) async {
        let result = await repository.markInvitationSeen(invitationId: invitationId, userId: nil)
        switch result {
        case .success:
            print("✅ Marked invitation \(invitationId) as seen")
            // persist final seen
            await persistFinalSeen(invitationId: invitationId)
        case .failure(let error):
            print("❌ Failed to mark invitation seen (attempt \(attempt)): \(error)")
            if attempt < maxRetryCount {
                // simple linear retry with delay
                try? await Task.sleep(nanoseconds: UInt64(1_000_000_000))
                await markInvitationSeenWithRetry(invitationId: invitationId, attempt: attempt + 1)
            } else {
                // give up for now, clear local mark so it can be shown later
                await clearLocalSeen(invitationId: invitationId)
                // enqueue to persistent retry queue for background processing
                let action = PendingNetworkAction(id: invitationId,
                                                  type: .markSeen,
                                                  parameters: ["userId": ""],
                                                  attempt: attempt,
                                                  createdAt: Date())
                await PendingActionsRetryQueue.shared.add(action: action)
                // trigger background processing
                Task {
                    await PendingActionsRetryQueue.shared.processQueue()
                }
            }
        case .loading:
            break
        }
    }

    private func postDoubleCheckWithRetry(planId: String, action: String, comment: String?, attempt: Int = 1) async {
        var parameters: [String: Any] = ["action": action]
        if let comment = comment { parameters["comment"] = comment }

        let result = await repository.postDoubleCheck(planId: planId, parameters: parameters)
        switch result {
        case .success:
            print("✅ Double-check posted successfully")
            // trigger background processing
            Task {
                await PendingActionsRetryQueue.shared.processQueue()
            }
        case .failure(let error):
            print("❌ Failed double-check (attempt \(attempt)): \(error)")
            if attempt < maxRetryCount {
                try? await Task.sleep(nanoseconds: UInt64(1_000_000_000))
                await postDoubleCheckWithRetry(planId: planId, action: action, comment: comment, attempt: attempt + 1)
            } else {
                // final failure - enqueue persistent retry
                var params: [String: String] = ["action": action]
                if let c = comment { params["comment"] = c }
                let netAction = PendingNetworkAction(id: planId,
                                                     type: .doubleCheck,
                                                     parameters: params,
                                                     attempt: attempt,
                                                     createdAt: Date())
                await PendingActionsRetryQueue.shared.add(action: netAction)
                Task {
                    await PendingActionsRetryQueue.shared.processQueue()
                }
            }
        case .loading:
            break
        }
    }

    // MARK: - Local seen tracking (simple)
    private func hasLocallySeen(invitationId: String) async -> Bool {
        return await PendingActionsCoreStore.shared.hasSeenInvitation(id: invitationId)
    }

    private func markLocallySeen(invitationId: String) async {
        await PendingActionsCoreStore.shared.addSeenInvitation(id: invitationId)
    }

    private func clearLocalSeen(invitationId: String) async {
        await PendingActionsCoreStore.shared.removeSeenInvitation(id: invitationId)
    }

    private func persistFinalSeen(invitationId: String) async {
        // For now same as local; could be extended to store in a different key
        await markLocallySeen(invitationId: invitationId)
    }

    // MARK: - Helpers
    private func rootViewController() -> UIViewController? {
        UIApplication.shared.connectedScenes
            .compactMap({ $0 as? UIWindowScene })
            .first?.windows.first(where: { $0.isKeyWindow })?.rootViewController
    }

    private func topViewController() -> UIViewController? {
        var top = rootViewController()
        while let presented = top?.presentedViewController {
            top = presented
        }
        return top
    }


}
