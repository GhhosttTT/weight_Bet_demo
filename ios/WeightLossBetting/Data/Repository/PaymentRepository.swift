import Foundation

class PaymentRepository: BaseRepository {
    static let shared = PaymentRepository()
    override init() {}
    
    private let apiService = APIService.shared
    private let cacheManager = CacheManager.shared
    
    func getBalance(userId: String, forceRefresh: Bool = false) async -> NetworkResult<Balance> {
        let cacheKey = "balance_\(userId)"
        
        // Check cache first if not forcing refresh
        if !forceRefresh, let cachedBalance: Balance = cacheManager.get(forKey: cacheKey) {
            return .success(cachedBalance)
        }
        
        let result = await safeApiCall { completion in
            self.apiService.getBalance(userId: userId, completion: completion)
        }
        
        // Cache successful result
        if case .success(let balance) = result {
            cacheManager.set(balance, forKey: cacheKey, expirationMinutes: 1)
        }
        
        return result
    }
    
    func getTransactionHistory(userId: String, forceRefresh: Bool = false) async -> NetworkResult<[Transaction]> {
        let cacheKey = "transactions_\(userId)"
        
        // Check cache first if not forcing refresh
        if !forceRefresh, let cachedTransactions: [Transaction] = cacheManager.get(forKey: cacheKey) {
            return .success(cachedTransactions)
        }
        
        let result = await safeApiCall { completion in
            self.apiService.getTransactionHistory(userId: userId, completion: completion)
        }
        
        // Cache successful result
        if case .success(let transactions) = result {
            cacheManager.set(transactions, forKey: cacheKey, expirationMinutes: 5)
        }
        
        return result
    }

    func getTransactionStatus(transactionId: String) async -> NetworkResult<TransactionStatusResult> {
        await safeApiCall { completion in
            self.apiService.getTransactionStatus(transactionId: transactionId, completion: completion)
        }
    }

    func resumeChargeIntent(transactionId: String) async -> NetworkResult<ChargeIntentResult> {
        await safeApiCall { completion in
            self.apiService.resumeChargeIntent(transactionId: transactionId, completion: completion)
        }
    }
    
    func createChargeIntent(amount: Double, idempotencyKey: String) async -> NetworkResult<ChargeIntentResult> {
        await safeApiCall { completion in
            self.apiService.createChargeIntent(amount: amount, idempotencyKey: idempotencyKey, completion: completion)
        }
    }

    func chargeInDemoMode(amount: Double, userId: String) async -> NetworkResult<DemoChargeResponse> {
        let paymentMethodId = "simulator_demo_\(userId)"
        let bindResult: NetworkResult<Void> = await safeApiCall { completion in
            self.apiService.bindPaymentMethod(
                userId: userId,
                paymentMethodId: paymentMethodId,
                completion: completion
            )
        }
        if case .failure(let error) = bindResult {
            return .failure(error)
        }

        return await safeApiCall { completion in
            self.apiService.chargeDemo(
                amount: amount,
                paymentMethodId: paymentMethodId,
                completion: completion
            )
        }
    }

    func createSetupIntent() async -> NetworkResult<SetupIntentResult> {
        await safeApiCall { completion in
            self.apiService.createSetupIntent(completion: completion)
        }
    }
    
    func withdraw(amount: Double, paymentMethodId: String) async -> NetworkResult<WithdrawResult> {
        let result = await safeApiCall { completion in
            self.apiService.withdraw(amount: amount, paymentMethodId: paymentMethodId, completion: completion)
        }
            
        return result
    }

    func createConnectOnboardingLink() async -> NetworkResult<ConnectOnboardingResult> {
        await safeApiCall { completion in
            self.apiService.createConnectOnboardingLink(completion: completion)
        }
    }
}
