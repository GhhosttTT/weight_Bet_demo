//
//  SettlementService.swift
//  WeightLossBetting
//
//  Created by AI Assistant on 2026-03-25.
//

import Foundation

class SettlementService {

    static let shared = SettlementService()
    private init() {}

    // Submit settlement claim
    func submitSettlementClaim(planId: String, myAchievement: Bool, opponentAchievement: Bool, expectedRound: Int, completion: @escaping (Result<Void, Error>) -> Void) {
        APIService.shared.submitSettlementChoice(
            planId: planId,
            selfAchieved: myAchievement,
            opponentAchieved: opponentAchievement,
            expectedRound: expectedRound
        ) { result in
            switch result {
            case .success(let receipt):
                guard receipt.planId == planId && receipt.round == expectedRound else {
                    completion(.failure(NetworkError.unknownError("回执轮次未确认，请重新读取结算状态")))
                    return
                }
                completion(.success(()))
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }

    func getSettlementSelectionStatus(
        planId: String,
        completion: @escaping (Result<SettlementSelectionStatus, Error>) -> Void
    ) {
        APIService.shared.getSettlementSelectionStatus(planId: planId, completion: completion)
    }

}

// Only the status displayed by the server can bind a local choice.
struct SettlementRoundDraft {
    private var visibleRound: Int?
    private var myChoice: Bool?
    private var opponentChoice: Bool?

    @discardableResult
    mutating func show(_ round: Int?, reset: Bool = false) -> Bool {
        let validRound = round.flatMap { (1...3).contains($0) ? $0 : nil }
        guard reset || visibleRound != validRound else { return false }
        visibleRound = validRound
        myChoice = nil
        opponentChoice = nil
        return true
    }

    mutating func select(_ mySegment: Int, _ opponentSegment: Int, shownRound: Int) {
        guard visibleRound == shownRound else { return }
        myChoice = option(mySegment)
        opponentChoice = option(opponentSegment)
    }

    func choice(for shownRound: Int) -> (round: Int, me: Bool, opponent: Bool)? {
        guard visibleRound == shownRound, let me = myChoice, let opponent = opponentChoice else { return nil }
        return (shownRound, me, opponent)
    }

    private func option(_ segment: Int) -> Bool? {
        if segment == 0 { return false }
        if segment == 1 { return true }
        return nil
    }
}
