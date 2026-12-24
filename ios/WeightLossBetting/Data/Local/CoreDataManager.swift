import Foundation
import CoreData

class CoreDataManager {
    static let shared = CoreDataManager()
    
    private init() {}
    
    lazy var persistentContainer: NSPersistentContainer = {
        let container = NSPersistentContainer(name: "WeightLossBetting")
        for description in container.persistentStoreDescriptions {
            description.shouldMigrateStoreAutomatically = true
            description.shouldInferMappingModelAutomatically = true
        }
        container.loadPersistentStores { description, error in
            if let error = error {
                fatalError("Unable to load persistent stores: \(error)")
            }
        }
        return container
    }()
    
    var context: NSManagedObjectContext {
        return persistentContainer.viewContext
    }
    
    func saveContext() {
        let context = persistentContainer.viewContext
        if context.hasChanges {
            do {
                try context.save()
            } catch {
                let nserror = error as NSError
                fatalError("Unresolved error \(nserror), \(nserror.userInfo)")
            }
        }
    }
    
    // MARK: - User Cache
    
    func cacheUser(_ user: User) {
        // Disabled to avoid CoreData model loading errors
        print("⚠️ CoreData caching disabled for user: \(user.nickname)")
    }
    
    func getCachedUser(id: String) -> User? {
        let fetchRequest: NSFetchRequest<UserEntity> = UserEntity.fetchRequest()
        fetchRequest.predicate = NSPredicate(format: "id == %@", id)
        
        do {
            let results = try context.fetch(fetchRequest)
            return results.first?.toUser()
        } catch {
            print("Error fetching cached user: \(error)")
            return nil
        }
    }
    
    // MARK: - Betting Plan Cache
    
    func cacheBettingPlan(_ plan: BettingPlan) {
        // Disabled to avoid CoreData model loading errors
        print("⚠️ CoreData caching disabled for plan: \(plan.id)")
    }
    
    func getCachedBettingPlans(userId: String) -> [BettingPlan] {
        let fetchRequest: NSFetchRequest<BettingPlanEntity> = BettingPlanEntity.fetchRequest()
        fetchRequest.predicate = NSPredicate(format: "creatorId == %@ OR participantId == %@", userId, userId)
        
        do {
            let results = try context.fetch(fetchRequest)
            return results.compactMap { $0.toBettingPlan() }
        } catch {
            print("Error fetching cached plans: \(error)")
            return []
        }
    }

    func getCachedBettingPlan(id: String) -> BettingPlan? {
        let fetchRequest: NSFetchRequest<BettingPlanEntity> = BettingPlanEntity.fetchRequest()
        fetchRequest.predicate = NSPredicate(format: "id == %@", id)
        fetchRequest.fetchLimit = 1
        do {
            return try context.fetch(fetchRequest).first?.toBettingPlan()
        } catch {
            print("Error fetching cached betting plan: \(error)")
            return nil
        }
    }
    
    // MARK: - Offline Check-In Queue
    
    func cacheCheckIn(_ checkIn: CheckIn) {
        // Disabled to avoid CoreData model loading errors
        print("⚠️️ CoreData caching disabled for check-in: \(checkIn.id)")
    }
    
    func getCachedCheckIns(planId: String) -> [CheckIn] {
        // Disabled to avoid CoreData model loading errors
        print("⚠️️ CoreData caching disabled for getting check-ins")
        return []
    }

    // MARK: - Offline Check-In Queue
    
    // Only immutable values leave the private context. Caller holds the session gate;
    // this context never calls authentication or waits for a network request.
    private func withOfflineContext<T>(_ body: (NSManagedObjectContext) throws -> T) -> T? {
        let worker = persistentContainer.newBackgroundContext()
        var result: T?
        worker.performAndWait {
            do { result = try body(worker) }
            catch { worker.rollback(); result = nil }
        }
        return result
    }

    func saveOfflineCheckIn(_ event: OfflineCheckInEvent) -> Bool {
        return withOfflineContext { worker in
            let entity = OfflineCheckInEntity(context: worker)
            entity.id = event.id
            entity.userId = event.owner
            entity.planId = event.plan
            entity.weight = event.weight
            entity.note = event.note
            entity.photoUrl = event.photo
            entity.createdAt = event.capturedAt
            entity.checkInDay = event.day
            entity.synced = false
            entity.syncState = "pending"
            try worker.save()
            return true
        } ?? false
    }

    func getOfflineCheckIns(owner: String, uploadableOnly: Bool = false) -> [OfflineCheckInEvent]? {
        guard !owner.isEmpty else { return [] }
        return withOfflineContext { worker in
            let request: NSFetchRequest<OfflineCheckInEntity> = OfflineCheckInEntity.fetchRequest()
            request.predicate = uploadableOnly
                ? NSPredicate(format: "userId == %@ AND synced == NO AND checkInDay != nil AND syncState == %@", owner, "pending")
                : NSPredicate(format: "userId == %@ AND (synced == NO OR checkInDay == nil)", owner)
            request.sortDescriptors = [NSSortDescriptor(key: "createdAt", ascending: true), NSSortDescriptor(key: "id", ascending: true)]
            return try worker.fetch(request).map { self.eventValue($0) }
        }
    }

    private func eventValue(_ entity: OfflineCheckInEntity) -> OfflineCheckInEvent {
        return OfflineCheckInEvent(id: entity.id, owner: entity.userId, plan: entity.planId,
            day: entity.checkInDay, weight: entity.weight, note: entity.note, photo: entity.photoUrl,
            capturedAt: entity.createdAt, state: entity.syncState, synced: entity.synced)
    }

    func transitionOfflineCheckIn(_ event: OfflineCheckInEvent, from: String, to: String) -> Bool {
        guard let day = event.day, !event.owner.isEmpty else { return false }
        return withOfflineContext { worker in
            let request: NSFetchRequest<OfflineCheckInEntity> = OfflineCheckInEntity.fetchRequest()
            request.predicate = NSPredicate(format: "id == %@ AND userId == %@ AND planId == %@ AND checkInDay == %@ AND synced == NO AND syncState == %@", event.id, event.owner, event.plan, day, from)
            let rows = try worker.fetch(request)
            guard rows.count == 1, let entity = rows.first,
                  self.eventValue(entity).samePayload(as: event) else { return false }
            entity.syncState = to
            if to == "synced" { entity.synced = true }
            try worker.save()
            return true
        } ?? false
    }

    // MARK: - Clear Cache
    
    func clearAllCache() {
        let entities = ["UserEntity", "BettingPlanEntity", "CheckInEntity"]
        
        for entityName in entities {
            let fetchRequest = NSFetchRequest<NSFetchRequestResult>(entityName: entityName)
            let deleteRequest = NSBatchDeleteRequest(fetchRequest: fetchRequest)
            
            do {
                try context.execute(deleteRequest)
                saveContext()
            } catch {
                print("Error clearing \(entityName): \(error)")
            }
        }
    }
}

// MARK: - Entity Extensions

extension UserEntity {
    func toUser() -> User? {
        guard let gender = Gender(rawValue: gender) else {
            return nil
        }
        
        return User(
            id: id,
            email: email,
            nickname: nickname,
            gender: gender,
            age: Int(age),
            height: height,
            currentWeight: currentWeight,
            targetWeight: targetWeight > 0 ? targetWeight : nil,
            paymentMethod: nil,
            createdAt: Date(),
            updatedAt: updatedAt ?? Date()
        )
    }
}

extension BettingPlanEntity {
    func toBettingPlan() -> BettingPlan? {
        guard let status = PlanStatus(rawValue: status) else {
            return nil
        }
        
        // Note: CoreData model doesn't have all fields, return minimal plan
        // This is mainly used for offline cache, so using default values is acceptable
        return BettingPlan(
            id: id,
            creatorId: creatorId,
            creatorNickname: nil,
            creatorEmail: nil,
            participantId: participantId,
            participantNickname: nil,
            participantEmail: nil,
            status: status,
            betAmount: betAmount,
            startDate: startDate,
            endDate: endDate,
            description: planDescription,
            creatorInitialWeight: 0,
            creatorTargetWeight: 0,
            creatorTargetWeightLoss: 0,
            participantInitialWeight: nil,
            participantTargetWeight: nil,
            participantTargetWeightLoss: nil,
            createdAt: updatedAt ?? Date(),
            activatedAt: nil,
            abandonedBy: nil,
            abandonedAt: nil,
            expiryCheckedAt: nil
        )
    }
}

extension CheckInEntity {
    func toCheckIn() -> CheckIn? {
        guard let reviewStatus = ReviewStatus(rawValue: reviewStatus) else {
            return nil
        }
        
        return CheckIn(
            id: id,
            userId: userId,
            planId: planId,
            weight: weight,
            checkInDate: checkInDate,
            photoUrl: photoUrl,
            note: note,
            reviewStatus: reviewStatus,
            reviewerId: nil,
            reviewComment: nil,
            createdAt: checkInDate
        )
    }
}

extension OfflineCheckInEntity {
    func toCheckIn() -> CheckIn {
        return CheckIn(
            id: id,
            userId: userId,
            planId: planId,
            weight: weight,
            checkInDate: createdAt,
            photoUrl: photoUrl,
            note: note,
            reviewStatus: .pending,
            reviewerId: nil,
            reviewComment: nil,
            createdAt: createdAt
        )
    }
}
