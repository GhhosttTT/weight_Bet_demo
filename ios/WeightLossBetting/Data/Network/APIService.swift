import Foundation
import Alamofire

class APIService {
    static let shared = APIService()
    
    private let baseURL: String
    let isDemoPaymentProvider: Bool
    private let session: Session
    private let decoder: JSONDecoder
    
    private init() {
        let info = Bundle.main.infoDictionary ?? [:]
        // Read base URL from Info.plist for environment configuration
        if let configured = info["API_BASE_URL"] as? String,
           !configured.isEmpty,
           !configured.contains("$(") {
            baseURL = configured
        } else {
            baseURL = "https://api.invalid/api"
        }
        let configuredPaymentProvider = (info["PAYMENT_PROVIDER"] as? String) ?? "stripe"
        isDemoPaymentProvider = configuredPaymentProvider.lowercased() == "demo"

        let configuration = URLSessionConfiguration.default
        configuration.timeoutIntervalForRequest = 60  // 增加请求超时时间
        configuration.timeoutIntervalForResource = 120  // 增加资源超时时间
        configuration.waitsForConnectivity = false  // 不等待网络连接
        configuration.httpAdditionalHeaders = ["Accept-Language": AppLanguage.current]
        
        // Combine auth and retry interceptors
        let authInterceptor = AuthInterceptor()
        let retryInterceptor = RetryInterceptor()
        let compositeInterceptor = Interceptor(adapters: [authInterceptor], retriers: [authInterceptor, retryInterceptor])
        
        // Add error monitoring
        let errorMonitor = ErrorInterceptor()

        // Configure the JSON decoder for date parsing
        let decoder = JSONDecoder()
        // Use custom date decoding strategy to handle multiple formats
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let dateString = try container.decode(String.self)
            
            // Try ISO8601 first (most common)
            let iso8601Formatter = ISO8601DateFormatter()
            iso8601Formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            if let date = iso8601Formatter.date(from: dateString) {
                return date
            }
            
            // Try without fractional seconds
            iso8601Formatter.formatOptions = [.withInternetDateTime]
            if let date = iso8601Formatter.date(from: dateString) {
                return date
            }
            
            // Fallback to DateFormatter for other formats
            let dateFormatter = DateFormatter()
            dateFormatter.locale = Locale(identifier: "en_US_POSIX")
            dateFormatter.timeZone = TimeZone(secondsFromGMT: 0)
            
            // Common date formats
            let formats = [
                "yyyy-MM-dd'T'HH:mm:ss.SSSSSS",
                "yyyy-MM-dd'T'HH:mm:ss.SSS",
                "yyyy-MM-dd'T'HH:mm:ss",
                "yyyy-MM-dd HH:mm:ss",
                "yyyy-MM-dd"
            ]
            
            for format in formats {
                dateFormatter.dateFormat = format
                if let date = dateFormatter.date(from: dateString) {
                    return date
                }
            }
            
            // If all else fails, throw error
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Cannot decode date string \(dateString)")
        }
        decoder.nonConformingFloatDecodingStrategy = .convertFromString(positiveInfinity: "Inf", negativeInfinity: "-Inf", nan: "NaN")
        self.decoder = decoder
        
        session = Session(
            configuration: configuration,
            interceptor: compositeInterceptor,
            eventMonitors: [errorMonitor, authInterceptor]
        )
        
        // Print base URL for debugging
        print("🔧 APIService baseURL: \(baseURL)")
    }
    
    // MARK: - Auth Endpoints

    func fetchLocale(completion: @escaping (Result<LocaleConfigResponse, Error>) -> Void) {
        session.request("\(baseURL)/config/locale", method: .get)
            .validate()
            .responseDecodable(of: LocaleConfigResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func login(email: String, password: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let request = LoginRequest(email: email, password: password)

        session.request("\(baseURL)/auth/login",
                       method: .post,
                       parameters: request,
                       encoder: JSONParameterEncoder.default,
                       headers: ["Content-Type": "application/json"])
            .validate()
            .responseDecodable(of: AuthResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func register(email: String, password: String, nickname: String, gender: Gender, age: Int, height: Double, currentWeight: Double, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let request = RegisterRequest(
            email: email,
            password: password,
            nickname: nickname,
            gender: gender.rawValue,
            age: age,
            height: height,
            currentWeight: currentWeight,
            referralCode: referralCode,
            growthSource: growthSource,
            growthCampaign: growthCampaign
        )
        
        session.request("\(baseURL)/auth/register",
                       method: .post,
                       parameters: request,
                       encoder: JSONParameterEncoder.json)
            .validate()
            .responseDecodable(of: AuthResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func refreshToken(refreshToken: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        let parameters = ["refresh_token": refreshToken]
        
        session.request("\(baseURL)/auth/refresh",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: AuthResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func logout(refreshToken: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/auth/logout",
                       method: .post,
                       parameters: ["refresh_token": refreshToken],
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func redeemHandoff(code: String, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        session.request("\(baseURL)/auth/handoff/redeem",
                       method: .post,
                       parameters: ["code": code],
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: AuthResponse.self) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func googleLogin(idToken: String, nonce: String, referralCode: String? = nil, growthSource: String? = nil, growthCampaign: String? = nil, completion: @escaping (Result<AuthResponse, Error>) -> Void) {
        var parameters: [String: String] = ["id_token": idToken, "nonce": nonce]
        if let referralCode, !referralCode.isEmpty {
            parameters["referral_code"] = referralCode
        }
        if let growthSource, !growthSource.isEmpty { parameters["growth_source"] = growthSource }
        if let growthCampaign, !growthCampaign.isEmpty { parameters["growth_campaign"] = growthCampaign }
        
        session.request("\(baseURL)/auth/google",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: AuthResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Generic Request Method
    func request<T: Codable>(
        endpoint: String,
        method: HTTPMethod = .get,
        parameters: [String: Any]? = nil,
        encoding: ParameterEncoding = URLEncoding.default,
        headers: HTTPHeaders? = nil,
        completion: @escaping (Result<T, Error>) -> Void
    ) {
        let url = "\(baseURL)\(endpoint)"
        
        session.request(
            url,
            method: method,
            parameters: parameters,
            encoding: encoding,
            headers: headers
        )
        .validate()
        .responseDecodable(of: APIResponse<T>.self) { response in
            self.handleResponse(response, completion: completion)
        }
    }
    
    // MARK: - User Endpoints
    
    func getUserProfile(userId: String, completion: @escaping (Result<User, Error>) -> Void) {
        session.request("\(baseURL)/users/\(userId)",
                       method: .get)
            .validate()
            .responseDecodable(of: User.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func updateUserProfile(userId: String, parameters: [String: Any], completion: @escaping (Result<User, Error>) -> Void) {
        session.request("\(baseURL)/users/\(userId)",
                       method: .put,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: User.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func bindPaymentMethod(userId: String, parameters: [String: Any], completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/users/\(userId)/payment-methods",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func deleteUserAccount(userId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/users/\(userId)",
                       method: .delete)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }
    
    func searchUserByEmail(email: String, completion: @escaping (Result<UserPreview, Error>) -> Void) {
        let url = "\(baseURL)/users/search?email=\(email.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? "")"
        session.request(url, method: .get)
            .validate()
            .responseData { response in
                guard let data = response.data else {
                    completion(.failure(response.error ?? NSError(domain: "APIService", code: -1, userInfo: [NSLocalizedDescriptionKey: "No data received"])))
                    return
                }

                // 1. Try APIResponse<UserPreview>
                if let apiResponse = try? self.decoder.decode(APIResponse<UserPreview>.self, from: data), apiResponse.success, let user = apiResponse.data {
                    completion(.success(user))
                    return
                }

                // 2. Try plain UserPreview
                if let user = try? self.decoder.decode(UserPreview.self, from: data) {
                    completion(.success(user))
                    return
                }

                // 3. Fallback: error
                let errorMessage: String
                if let apiResponse = try? self.decoder.decode(APIResponse<UserPreview>.self, from: data) {
                    errorMessage = apiResponse.error ?? apiResponse.message ?? "Unknown error"
                } else {
                    errorMessage = "Failed to decode user info"
                }
                let error = NSError(domain: "APIService", code: -1, userInfo: [NSLocalizedDescriptionKey: errorMessage])
                completion(.failure(error))
            }
    }
    
    // MARK: - Betting Plan Endpoints
    
    func createBettingPlan(parameters: [String: Any], completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: BettingPlan.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getBettingPlan(planId: String, completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)",
                       method: .get)
            .validate()
            .responseDecodable(of: BettingPlan.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getUserBettingPlans(userId: String, status: String? = nil, completion: @escaping (Result<[BettingPlan], Error>) -> Void) {
        var parameters: [String: String] = [:]
        if let status = status {
            parameters["status"] = status
        }
        
        session.request("\(baseURL)/betting-plans/users/\(userId)/plans",
                       method: .get,
                       parameters: parameters)
            .validate()
            .responseDecodable(of: [BettingPlan].self, decoder: decoder) { [weak self] response in
                self?.handleDirectResponse(response, completion: completion)
            }
    }
    
    func acceptBettingPlan(planId: String, parameters: [String: Any], completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/accept",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: BettingPlan.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func confirmBettingPlan(planId: String, completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/confirm",
                       method: .post)
            .validate()
            .responseDecodable(of: BettingPlan.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func rejectBettingPlan(planId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/reject",
                       method: .post)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }
    
    func cancelBettingPlan(planId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/cancel",
                       method: .post)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func revokeBettingPlan(planId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/revoke",
                       method: .post)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func createResultShare(planId: String, displayMode: String = "metric", completion: @escaping (Result<String, Error>) -> Void) {
        let parameters = ["display_mode": displayMode]
        session.request("\(baseURL)/growth/plans/\(planId)/result-share",
                       method: .post, parameters: parameters)
            .validate()
            .responseDecodable(of: [String: String].self) { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(response.value?["share_url"] ?? ""))
                }
            }
    }
    
    func giveUpBettingPlan(planId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        let parameters = ["confirmation": true]
        session.request("\(baseURL)/betting-plans/\(planId)/abandon",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }
    
    func inviteParticipant(planId: String, inviteeEmail: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        let parameters = ["invitee_email": inviteeEmail]
        
        session.request("\(baseURL)/betting-plans/\(planId)/invite",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: Invitation.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Invitation Endpoints
    
    func getInvitations(status: String? = nil, completion: @escaping (Result<[Invitation], Error>) -> Void) {
        var parameters: [String: Any] = [:]
        if let status = status {
            parameters["status"] = status
        }
        
        session.request("\(baseURL)/invitations",
                       method: .get,
                       parameters: parameters)
            .validate()
            .responseDecodable(of: [Invitation].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getInvitationDetails(invitationId: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        session.request("\(baseURL)/invitations/\(invitationId)",
                       method: .get)
            .validate()
            .responseDecodable(of: Invitation.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func markInvitationViewed(invitationId: String, completion: @escaping (Result<Invitation, Error>) -> Void) {
        session.request("\(baseURL)/invitations/\(invitationId)/view",
                       method: .post)
            .validate()
            .responseDecodable(of: Invitation.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Abandon Plan Endpoint
    
    func abandonPlan(planId: String, confirmation: Bool, completion: @escaping (Result<AbandonPlanResult, Error>) -> Void) {
        let parameters = ["confirmation": confirmation]
        
        session.request("\(baseURL)/betting-plans/\(planId)/abandon",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: AbandonPlanResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Check-In Endpoints
    
    // Offline-only route: capture the original identity, never use shared retry/adapters.
    func uploadOfflineCheckIn(_ event: OfflineCheckInEvent, identity: OnlineAuthIdentity,
        completion: @escaping (OfflineCheckInReceipt?) -> Void) {
        guard let current = AuthRepository.shared.onlineSession(), current.identity == identity,
              event.owner == identity.ownerId, let day = event.day,
              let url = URL(string: "\(baseURL)/check-ins") else { completion(nil); return }
        var payload: [String: Any] = ["plan_id": event.plan, "weight": event.weight, "check_in_date": day]
        if let note = event.note { payload["note"] = note }
        if let photo = event.photo { payload["photo_url"] = photo }
        guard let data = try? JSONSerialization.data(withJSONObject: payload) else { completion(nil); return }
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 120
        config.waitsForConnectivity = false
        config.httpAdditionalHeaders = ["Accept-Language": AppLanguage.current]
        // Default platform TLS verification, no credentials/cookies/cache from another session.
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        let delegate = OfflineSingleAttemptDelegate()
        let client = URLSession(configuration: config, delegate: delegate, delegateQueue: nil)
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("Bearer " + current.accessToken, forHTTPHeaderField: "Authorization")
        request.setValue(String(data.count), forHTTPHeaderField: "Content-Length")
        // Body stream cannot be recreated; the delegate denies any request for a replacement body.
        request.httpBodyStream = InputStream(data: data)
        guard AuthRepository.shared.isCurrent(identity) else { client.invalidateAndCancel(); completion(nil); return }
        client.dataTask(with: request) { body, response, error in
            defer { client.finishTasksAndInvalidate() }
            guard error == nil, (response as? HTTPURLResponse)?.statusCode == 201,
                  let body = body, let receipt = try? JSONDecoder().decode(OfflineCheckInReceipt.self, from: body),
                  receipt.matches(event), AuthRepository.shared.isCurrent(identity) else { completion(nil); return }
            completion(receipt)
        }.resume()
    }

    func createCheckIn(parameters: [String: Any], completion: @escaping (Result<CheckIn, Error>) -> Void) {
        session.request("\(baseURL)/check-ins",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: CheckIn.self, decoder: decoder) { response in
                let code = response.response?.statusCode
                if let owner = parameters["user_id"] as? String,
                   let plan = parameters["plan_id"] as? String,
                   let day = parameters["check_in_date"] as? String,
                   case .success(let decoded) = response.result,
                   let record = confirmedOnlineCheckIn(status: code, raw: response.data, record: decoded,
                       owner: owner, plan: plan, day: day) {
                    completion(.success(record)); return
                }
                if let code = code, (400..<500).contains(code) {
                    self.handleDirectResponse(response, completion: completion)
                } else {
                    completion(.failure(CheckInResultUnconfirmed()))
                }
            }
    }
    
    func getCheckInHistory(planId: String, userId: String? = nil, completion: @escaping (Result<[CheckIn], Error>) -> Void) {
        // Use the correct backend endpoint format
        guard let userId = userId else {
            completion(.failure(NSError(domain: "APIError", code: -1, userInfo: [NSLocalizedDescriptionKey: "User ID is required"])))
            return
        }
        
        session.request("\(baseURL)/check-ins/plan/\(planId)/user/\(userId)",
                       method: .get)
            .validate()
            .responseDecodable(of: [CheckIn].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getProgress(planId: String, userId: String, completion: @escaping (Result<ProgressStats, Error>) -> Void) {
        session.request("\(baseURL)/check-ins/plan/\(planId)/progress",
                       method: .get)
            .validate()
            .responseDecodable(of: ProgressStats.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func uploadCheckInPhoto(checkInId: String, imageData: Data, completion: @escaping (Result<String, Error>) -> Void) {
        session.upload(
            multipartFormData: { multipartFormData in
                multipartFormData.append(imageData, withName: "photo", fileName: "checkin.jpg", mimeType: "image/jpeg")
            },
            to: "\(baseURL)/check-ins/\(checkInId)/photo/upload"
        )
        .validate()
        .responseDecodable(of: CheckIn.self, decoder: decoder) { response in
            switch response.result {
            case .success(let checkIn):
                if let photoUrl = checkIn.photoUrl {
                    completion(.success(photoUrl))
                } else {
                    let error = NSError(domain: "APIError", code: -1,
                                      userInfo: [NSLocalizedDescriptionKey: "Photo upload response did not include a URL"])
                    completion(.failure(error))
                }
            case .failure(let error):
                completion(.failure(error))
            }
        }
    }

    func revokeResultShare(planId: String, completion: @escaping (Result<Bool, Error>) -> Void) {
        session.request("\(baseURL)/growth/plans/\(planId)/result-share/revoke",
                       method: .post)
            .validate()
            .responseDecodable(of: [String: Bool].self) { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(response.value?["revoked"] ?? false))
                }
            }
    }

    func recordResultShareClick(token: String, anonymousId: String, source: String = "ios") {
        session.request("\(baseURL)/growth/result-shares/\(token)/share-clicked",
                       method: .post,
                       parameters: ["source": source, "anonymous_id": anonymousId],
                       encoding: JSONEncoding.default)
            .validate()
            .response { _ in }
    }

    func recordRegisterStarted(referralCode: String, anonymousId: String, source: String = "ios_register", campaign: String? = nil) {
        var parameters: [String: String] = [
            "event_name": "register_started",
            "referral_code": referralCode,
            "anonymous_id": anonymousId,
            "source": source,
        ]
        if let campaign, !campaign.isEmpty { parameters["campaign"] = campaign }
        session.request("\(baseURL)/growth/public-events",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { _ in }
    }
    
    func reviewCheckIn(checkInId: String, approved: Bool, comment: String?, completion: @escaping (Result<Void, Error>) -> Void) {
        var parameters: [String: Any] = [
            "review_status": approved ? "approved" : "rejected"
        ]
        if let comment = comment {
            parameters["review_comment"] = comment
        }
        
        session.request("\(baseURL)/check-ins/\(checkInId)/review",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }
    
    // MARK: - Payment Endpoints
    
    func getBalance(userId: String, completion: @escaping (Result<Balance, Error>) -> Void) {
        // Backend route is: /api/payments/users/{user_id}/balance
        session.request("\(baseURL)/payments/users/\(userId)/balance",
                       method: .get)
            .validate()
            .responseDecodable(of: Balance.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getTransactionHistory(userId: String, completion: @escaping (Result<[Transaction], Error>) -> Void) {
        // Backend route is: /api/payments/users/{user_id}/transactions
        session.request("\(baseURL)/payments/users/\(userId)/transactions",
                       method: .get)
            .validate()
            .responseDecodable(of: [Transaction].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func getTransactionStatus(transactionId: String, completion: @escaping (Result<TransactionStatusResult, Error>) -> Void) {
        session.request("\(baseURL)/payments/transactions/\(transactionId)",
                       method: .get)
            .validate()
            .responseDecodable(of: TransactionStatusResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func resumeChargeIntent(transactionId: String, completion: @escaping (Result<ChargeIntentResult, Error>) -> Void) {
        session.request("\(baseURL)/payments/transactions/\(transactionId)/resume")
            .validate()
            .responseDecodable(of: ChargeIntentResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func createChargeIntent(amount: Double, idempotencyKey: String, completion: @escaping (Result<ChargeIntentResult, Error>) -> Void) {
        let parameters: [String: Any] = ["amount": amount, "idempotencyKey": idempotencyKey]
        session.request("\(baseURL)/payments/charge/intent",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: ChargeIntentResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func bindPaymentMethod(userId: String, paymentMethodId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        let parameters = ["payment_method_id": paymentMethodId]
        session.request("\(baseURL)/users/\(userId)/payment-methods",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func chargeDemo(amount: Double, paymentMethodId: String, completion: @escaping (Result<DemoChargeResponse, Error>) -> Void) {
        let parameters: [String: Any] = [
            "amount": amount,
            "paymentMethodId": paymentMethodId
        ]
        session.request("\(baseURL)/payments/charge",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: DemoChargeResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func createSetupIntent(completion: @escaping (Result<SetupIntentResult, Error>) -> Void) {
        session.request("\(baseURL)/payments/setup-intent",
                       method: .post)
            .validate()
            .responseDecodable(of: SetupIntentResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func withdraw(amount: Double, paymentMethodId: String, completion: @escaping (Result<WithdrawResult, Error>) -> Void) {
        let parameters: [String: Any] = [
            "amount": amount,
            "payment_method_id": paymentMethodId
        ]
        
        session.request("\(baseURL)/payments/withdraw",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: WithdrawResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func createConnectOnboardingLink(completion: @escaping (Result<ConnectOnboardingResult, Error>) -> Void) {
        session.request("\(baseURL)/payments/connect/onboarding", method: .post)
            .validate()
            .responseDecodable(of: ConnectOnboardingResult.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Social Endpoints
    
    func getLeaderboard(type: String, limit: Int = 100, completion: @escaping (Result<[LeaderboardEntry], Error>) -> Void) {
        session.request("\(baseURL)/social/leaderboard/\(type)",
                       method: .get,
                       parameters: ["limit": limit])
            .validate()
            .responseDecodable(of: [LeaderboardEntry].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func postComment(planId: String, content: String, completion: @escaping (Result<Comment, Error>) -> Void) {
        let parameters = ["content": content]
        
        session.request("\(baseURL)/social/plans/\(planId)/comments",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: Comment.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getComments(planId: String, completion: @escaping (Result<[Comment], Error>) -> Void) {
        session.request("\(baseURL)/social/plans/\(planId)/comments",
                       method: .get)
            .validate()
            .responseDecodable(of: [Comment].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getUserBadges(userId: String, completion: @escaping (Result<[Badge], Error>) -> Void) {
        session.request("\(baseURL)/social/users/\(userId)/badges",
                       method: .get)
            .validate()
            .responseDecodable(of: [Badge].self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    // MARK: - Notification Endpoints
    
    func registerDeviceToken(token: String, completion: @escaping (Result<Void, Error>) -> Void) {
        let parameters = ["token": token, "platform": "ios"]
        
        session.request("\(baseURL)/notifications/register",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    // MARK: - Pending Actions Endpoints

    func getPendingActions(completion: @escaping (Result<PendingActionsResponse, Error>) -> Void) {
        session.request("\(baseURL)/me/pending-actions", method: .get)
            .validate()
            .responseDecodable(of: PendingActionsResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    // MARK: - Settlement Choice Endpoints

    func submitSettlementChoice(
        planId: String,
        selfAchieved: Bool,
        opponentAchieved: Bool,
        expectedRound: Int,
        completion: @escaping (Result<SettlementChoiceResponse, Error>) -> Void
    ) {
        let parameters: [String: Any] = [
            "self_achieved": selfAchieved,
            "opponent_achieved": opponentAchieved,
            "expected_round": expectedRound
        ]
        session.request("\(baseURL)/settlement-choices/\(planId)",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: SettlementChoiceResponse.self, decoder: decoder) { response in
                if response.response?.statusCode == 409 {
                    completion(.failure(NetworkError.serverError(409, "结算轮次已更新，请重新选择")))
                    return
                }
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func getSettlementSelectionStatus(
        planId: String,
        completion: @escaping (Result<SettlementSelectionStatus, Error>) -> Void
    ) {
        session.request("\(baseURL)/settlement-choices/\(planId)/status", method: .get)
            .validate()
            .responseDecodable(of: SettlementSelectionStatus.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func submitDispute(
        settlementId: String,
        reason: String,
        completion: @escaping (Result<DisputeResponse, Error>) -> Void
    ) {
        let parameters: [String: Any] = ["reason": reason]
        session.request("\(baseURL)/settlements/\(settlementId)/dispute",
                        method: .post,
                        parameters: parameters,
                        encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: DisputeResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }

    func markInvitationSeen(invitationId: String, userId: String? = nil, completion: @escaping (Result<Void, Error>) -> Void) {
        var parameters: [String: Any] = [:]
        if let userId = userId {
            parameters["userId"] = userId
        }

        session.request("\(baseURL)/invitations/\(invitationId)/mark-seen",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    func postDoubleCheck(planId: String, parameters: [String: Any], completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/doublecheck",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(error))
                } else {
                    completion(.success(()))
                }
            }
    }

    // MARK: - Recommendation Endpoints

    func getRecommendation(useCache: Bool = true, completion: @escaping (Result<RecommendationResponse, Error>) -> Void) {
        var parameters: [String: String] = [:]
        if !useCache {
            parameters["use_cache"] = "false"
        }

        print("🔵 [APIService] Fetching recommendations from: \(baseURL)/recommendations/")
        session.request("\(baseURL)/recommendations/",
                       method: .get,
                       parameters: parameters)
            .validate()
            .responseDecodable(of: RecommendationResponse.self, decoder: decoder) { response in
                switch response.result {
                case .success:
                    print("✅ [APIService] Recommendations decoded successfully")
                case .failure(let error):
                    print("❌ [APIService] Failed to decode recommendations: \(error.localizedDescription)")
                    print("   Recommendation response could not be decoded")
                }
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func refreshRecommendation(completion: @escaping (Result<RecommendationResponse, Error>) -> Void) {
        session.request("\(baseURL)/recommendations/refresh",
                       method: .post)
            .validate()
            .responseDecodable(of: RecommendationResponse.self, decoder: decoder) { response in
                self.handleDirectResponse(response, completion: completion)
            }
    }


    
    // MARK: - Helper Methods
    
    private func handleResponse<T: Codable>(_ response: AFDataResponse<APIResponse<T>>, completion: @escaping (Result<T, Error>) -> Void) {
        switch response.result {
        case .success(let apiResponse):
            if apiResponse.success, let data = apiResponse.data {
                completion(.success(data))
            } else {
                let errorMessage = apiResponse.error ?? apiResponse.message ?? "Unknown error"
                let error = self.parseError(from: response.response, message: errorMessage)
                completion(.failure(error))
            }
        case .failure(let afError):
            let error = self.handleAFError(afError, response: response.response)
            completion(.failure(error))
        }
    }
    
    private func parseError(from response: HTTPURLResponse?, message: String) -> NetworkError {
        guard let statusCode = response?.statusCode else {
            return .unknownError(message)
        }
        
        switch statusCode {
        case 401:
            return .unauthorizedError(message)
        case 402:
            // Payment Required - Insufficient balance
            return .serverError(statusCode, message)
        case 400, 422:
            return .validationError(message)
        case 502:
            // Bad Gateway - 后端服务器问题
            return .serverError(statusCode, message)
        case 503:
            // Service Unavailable
            return .serverError(statusCode, "服务暂时不可用，请稍后再试")
        case 504:
            // Gateway Timeout
            return .timeoutError("服务器响应超时，请检查网络连接")
        case 500...599:
            return .serverError(statusCode, message)
        default:
            return .unknownError(message)
        }
    }
    
    private func handleAFError(_ error: AFError, response: HTTPURLResponse?) -> NetworkError {
        if let underlyingError = error.underlyingError as? URLError {
            switch underlyingError.code {
            case .timedOut:
                return .timeoutError("Request timed out. Please check your network connection.")
            case .notConnectedToInternet, .networkConnectionLost:
                return .networkError("No internet connection. Please check your network settings.")
            default:
                return .networkError(underlyingError.localizedDescription)
            }
        }
        
        if let statusCode = response?.statusCode {
            switch statusCode {
            case 401:
                return .unauthorizedError("Unauthorized. Please login again.")
            case 402:
                // Payment Required - Insufficient balance
                return .serverError(statusCode, error.localizedDescription)
            case 400, 422:
                return .validationError("Invalid request data.")
            case 500...599:
                return .serverError(statusCode, "Server error occurred.")
            default:
                return .unknownError(error.localizedDescription)
            }
        }
        
        return .unknownError(error.localizedDescription)
    }
    
    // MARK: - Helper Methods for Direct Response (no APIResponse wrapper)
    
    private func handleDirectResponse<T: Codable>(_ response: DataResponse<T, AFError>, completion: @escaping (Result<T, Error>) -> Void) {
        switch response.result {
        case .success(let value):
            completion(.success(value))
        case .failure(let error):
            print("❌ API request failed (HTTP \(response.response?.statusCode ?? -1))")
            
            if let statusCode = response.response?.statusCode {
                // Try to parse error message from response body
                var errorMessage = "HTTP \(statusCode): \(error.localizedDescription)"
                
                // 针对 502 错误提供更友好的提示
                if statusCode == 502 {
                    errorMessage = "服务器暂时无法访问，请检查：\n1. 后端服务是否正在运行\n2. 网络连接是否正常\n3. 服务器地址是否正确 (\(baseURL))"
                }
                
                if let data = response.data,
                   let errorResponse = try? JSONDecoder().decode(ErrorResponse.self, from: data),
                   let message = errorResponse.message ?? errorResponse.detail ?? errorResponse.error {
                    errorMessage = message
                }
                
                let networkError = parseError(from: response.response, message: errorMessage)
                completion(.failure(networkError))
            } else {
                let networkError = handleAFError(error, response: response.response)
                completion(.failure(networkError))
            }
        }
    }
}



// Never follow a redirect or supply credentials/body for a transport follow-up.
private final class OfflineSingleAttemptDelegate: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
    func urlSession(_ session: URLSession, task: URLSessionTask,
        needNewBodyStream completionHandler: @escaping (InputStream?) -> Void) {
        completionHandler(nil)
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust {
            completionHandler(.performDefaultHandling, nil)
        } else { completionHandler(.cancelAuthenticationChallenge, nil) }
    }
}
