import Foundation
import Alamofire

class APIService {
    static let shared = APIService()
    
    private let baseURL: String
    private let session: Session
    private let decoder: JSONDecoder
    
    private init() {
        // Read base URL from Info.plist for environment configuration
        if let info = Bundle.main.infoDictionary,
           let configured = info["API_BASE_URL"] as? String,
           !configured.isEmpty,
           !configured.contains("$(") {
            baseURL = configured
        } else {
            baseURL = "https://api.example.com/api"
        }

        let configuration = URLSessionConfiguration.default
        configuration.timeoutIntervalForRequest = 60  // 增加请求超时时间
        configuration.timeoutIntervalForResource = 120  // 增加资源超时时间
        configuration.waitsForConnectivity = false  // 不等待网络连接
        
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
            eventMonitors: [errorMonitor]
        )
        
        // Print base URL for debugging
        print("🔧 APIService baseURL: \(baseURL)")
    }
    
    // Health evidence is never persisted in a URL cache or followed to another host.
    private let privatePhotoSession: Session = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.timeoutIntervalForRequest = 15
        configuration.timeoutIntervalForResource = 30
        return Session(configuration: configuration, redirectHandler: Redirector(behavior: .doNotFollow))
    }()

    @discardableResult
    func loadPrivateCheckInPhoto(id: String, completion: @escaping (Result<Data, Error>) -> Void) -> (() -> Void)? {
        guard UUID(uuidString: id) != nil,
              let token = AuthRepository.shared.getAccessToken() else {
            completion(.failure(NetworkError.unauthorizedError("登录已过期，请重新登录后查看照片。")))
            return nil
        }
        let request = privatePhotoSession.request(
            "\(baseURL)/check-ins/\(id)/photo",
            headers: ["Authorization": "Bearer \(token)", "Cache-Control": "no-store"]
        )
        request.validate(statusCode: 200..<201).validate(contentType: ["image/jpeg", "image/png", "image/webp", "application/octet-stream"])
            .responseData { response in
                guard AuthRepository.shared.getAccessToken() == token else { return }
                switch response.result {
                case .success(let data):
                    let png = data.starts(with: [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
                    let jpeg = data.starts(with: [0xFF, 0xD8, 0xFF])
                    let webp = data.starts(with: Data("RIFF".utf8)) &&
                        data.dropFirst(8).starts(with: Data("WEBP".utf8))
                    if png || jpeg || webp {
                        completion(.success(data))
                    } else {
                        completion(.failure(NetworkError.unknownError("暂时无法读取这张照片。")))
                    }
                case .failure(let error):
                    switch response.response?.statusCode {
                    case 401:
                        completion(.failure(NetworkError.unauthorizedError("登录已过期，请重新登录后查看照片。")))
                    case 403:
                        completion(.failure(NetworkError.unknownError("当前账号没有权限查看这张照片。")))
                    case 404:
                        completion(.failure(NetworkError.unknownError("这张照片已失效或不存在。打卡记录不受影响。")))
                    default:
                        completion(.failure(self.userFacingError(error, response: response.response, data: nil, request: response.request)))
                    }
                }
            }
        return { request.cancel() }
    }

    // MARK: - Auth Endpoints
    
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                if response.response?.statusCode == 400,
                   let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   [payload["message"] as? String, payload["detail"] as? String]
                       .contains("登录交接链接已失效，请重新注册") {
                    completion(.failure(HandoffLoginNotice.expired))
                    return
                }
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                if response.response?.statusCode == 400, let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   let detail = payload["detail"] as? String ?? payload["message"] as? String {
                    switch detail {
                    case "无法删除账户: 存在进行中的对赌计划,请等待计划完成或取消",
                         "账户还有未结束的计划，请先完成或取消计划，再注销账户。":
                        completion(.failure(NetworkError.validationError("还有未结束的计划。请先完成或取消计划，再删除账户。")))
                        return
                    case "无法删除账户: 存在冻结资金,请等待结算完成",
                         "账户还有冻结资金，请等待结算完成后再注销。":
                        completion(.failure(NetworkError.validationError("账户仍有冻结资金。请先等待结算完成，再删除账户。")))
                        return
                    case "账户余额还未处理，请先处理余额；如果余额有误，请联系支持。":
                        completion(.failure(NetworkError.validationError("账户还有待处理余额。请先处理余额；有疑问请联系支持。")))
                        return
                    case "账户还有待处理的到账或出款交易，请等待处理完成后再注销。":
                        completion(.failure(NetworkError.validationError("账户还有交易在处理中。请等处理完成后再删除账户。")))
                        return
                    default:
                        break
                    }
                }
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
                    return
                }
                guard let data = response.data else {
                    completion(.failure(NetworkError.unknownError("没有收到用户信息，请稍后重试。")))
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

                completion(.failure(NetworkError.unknownError("无法读取用户信息，请稍后重试。")))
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
                if let status = response.response?.statusCode, [400, 403, 409].contains(status),
                   let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   let detail = payload["detail"] as? String ?? payload["message"] as? String {
                    let messages = [
                        "邀请已过期，无法接受该计划": "邀请已过期，未接受计划。",
                        "该邀请已被处理，无法再次接受": "邀请已被处理，不能再次接受。",
                        "该计划已有参与者，无法再次接受": "此计划已经有参与者，不能再次接受。",
                        "该计划已开始，无法再次接受": "计划已开始，不能再次接受。",
                        "计划状态不允许接受": "目前的计划状态不允许接受。",
                        "只有被邀请用户可以接受该计划": "当前账号不是这条邀请的受邀人。"
                    ]
                    if let message = messages[detail] {
                        completion(.failure(NetworkError.serverError(status, message)))
                        return
                    }
                }
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func confirmBettingPlan(planId: String, completion: @escaping (Result<BettingPlan, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/confirm",
                       method: .post)
            .validate()
            .responseDecodable(of: BettingPlan.self, decoder: decoder) { response in
                if response.response?.statusCode == 400,
                   let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   let detail = payload["detail"] as? String ?? payload["message"] as? String,
                   detail == "当前状态不需要确认" {
                    completion(.failure(NetworkError.serverError(400, "计划状态已变更，此次没有开始计划。")))
                    return
                }
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func rejectBettingPlan(planId: String, completion: @escaping (Result<Void, Error>) -> Void) {
        session.request("\(baseURL)/betting-plans/\(planId)/reject",
                       method: .post)
            .validate()
            .response { response in
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                if response.response?.statusCode == 400,
                   let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   let detail = payload["detail"] as? String ?? payload["message"] as? String,
                   detail == "只有待接受或待二次确认的计划可以取消" {
                    completion(.failure(NetworkError.serverError(400, "计划状态已变更，此次没有取消。")))
                    return
                }
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
                } else {
                    completion(.success(()))
                }
            }
    }

    func createResultShare(planId: String, displayMode: String = "metric", completion: @escaping (Result<String, Error>) -> Void) {
        let parameters = ["display_mode": displayMode]
        session.request("\(baseURL)/growth/plans/\(planId)/result-share",
                       method: .post, parameters: parameters, encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: [String: String].self) { response in
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
                } else {
                    completion(.success(()))
                }
            }
    }
    
    func inviteParticipant(planId: String, inviteeEmail: String, completion: @escaping (Result<InvitationCreationReceipt, Error>) -> Void) {
        let parameters = ["invitee_email": inviteeEmail]
        
        session.request("\(baseURL)/betting-plans/\(planId)/invite",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: InvitationCreationReceipt.self, decoder: decoder) { response in
                if let status = response.response?.statusCode, (200..<300).contains(status), response.error != nil {
                    completion(.failure(NetworkError.unknownError("服务已接收请求，但无法确认邀请结果。请先返回计划详情查看，不要重复提交。")))
                    return
                }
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
    
    func createCheckIn(parameters: [String: Any], completion: @escaping (Result<CheckIn, Error>) -> Void) {
        session.request("\(baseURL)/check-ins",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: CheckIn.self, decoder: decoder) { response in
                if let status = response.response?.statusCode, [400, 409].contains(status),
                   let data = response.data,
                   let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                   let detail = payload["detail"] as? String ?? payload["message"] as? String {
                    if detail == "今日已打卡" {
                        completion(.failure(CheckInWriteError.alreadyRecorded))
                        return
                    }
                    if status == 409 && detail == "计划已到期，不能补写打卡，请查看计划结算。" {
                        completion(.failure(CheckInWriteError.planEnded))
                        return
                    }
                }
                self.handleDirectResponse(response, completion: completion)
            }
    }
    
    func getCheckInHistory(planId: String, userId: String? = nil, completion: @escaping (Result<[CheckIn], Error>) -> Void) {
        // Use the correct backend endpoint format
        guard let userId = userId else {
            completion(.failure(NSError(domain: "APIError", code: -1, userInfo: [NSLocalizedDescriptionKey: "User ID is required"])))
            return
        }
        
        session.request("\(baseURL)/check-ins/plan/\(planId)/user/\(userId)",
                       method: .get,
                       headers: ["Cache-Control": "no-store, no-cache"],
                       requestModifier: { $0.cachePolicy = .reloadIgnoringLocalCacheData })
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
                                      userInfo: [NSLocalizedDescriptionKey: "照片上传结果无法确认，请重试上传照片。"])
                    completion(.failure(error))
                }
            case .failure(let error):
                completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
            }
        }
    }

    func revokeResultShare(planId: String, completion: @escaping (Result<Bool, Error>) -> Void) {
        session.request("\(baseURL)/growth/plans/\(planId)/result-share/revoke",
                       method: .post)
            .validate()
            .responseDecodable(of: [String: Bool].self) { response in
                if let error = response.error {
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
        completion: @escaping (Result<SettlementChoiceResponse, Error>) -> Void
    ) {
        let parameters: [String: Any] = [
            "self_achieved": selfAchieved,
            "opponent_achieved": opponentAchieved
        ]
        session.request("\(baseURL)/settlement-choices/\(planId)",
                       method: .post,
                       parameters: parameters,
                       encoding: JSONEncoding.default)
            .validate()
            .responseDecodable(of: SettlementChoiceResponse.self, decoder: decoder) { response in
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
                    completion(.failure(self.userFacingError(error, response: response.response, data: response.data, request: response.request)))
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
        return friendlyHTTPError(response?.statusCode, path: response?.url?.path ?? "", data: nil, fallback: message)
    }

    private func handleAFError(_ error: AFError, response: HTTPURLResponse?) -> NetworkError {
        userFacingError(error, response: response, data: nil, request: nil)
    }

    private func userFacingError(
        _ error: AFError, response: HTTPURLResponse?, data: Data?, request: URLRequest?
    ) -> NetworkError {
        if let status = response?.statusCode, !(200...299).contains(status) {
            return friendlyHTTPError(status, path: request?.url?.path ?? response?.url?.path ?? "", data: data)
        }
        var cause: Error? = error
        for _ in 0..<6 {
            guard let current = cause else { break }
            if let urlError = current as? URLError {
                switch urlError.code {
                case .timedOut:
                    return .timeoutError("请求超时，请稍后重试。")
                case .notConnectedToInternet, .networkConnectionLost:
                    return .networkError("网络未连接，请检查 Wi-Fi 或移动网络后重试。")
                case .cannotFindHost, .cannotConnectToHost:
                    return .networkError("暂时无法连接服务，请稍后重试。")
                default:
                    break
                }
            }
            cause = (current as? AFError)?.underlyingError
                ?? (current as NSError).userInfo[NSUnderlyingErrorKey] as? Error
        }
        if let status = response?.statusCode, (200...299).contains(status) {
            return .unknownError("服务返回的数据暂时无法读取，请稍后重试。")
        }
        return .unknownError("操作未完成，请稍后重试。")
    }

    private func friendlyHTTPError(_ status: Int?, path: String, data: Data?, fallback: String? = nil) -> NetworkError {
        let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
        let detail = json?["detail"] as? String ?? json?["message"] as? String ?? fallback
        // Show only messages with known business meaning, never raw response or exception text.
        let recognized: [String: String] = [
            "该计划已有邀请": "该计划已有邀请，请返回计划详情查看。",
            "今日已打卡": "今天已经打卡，可在打卡历史查看记录。",
            "打卡日期不在计划期间内": "今天不在这个计划的打卡日期范围内。",
            "账户余额不足": "账户可用余额不足，请核对金额。",
            "余额不足": "账户可用余额不足，请核对金额。",
            "登录账号已变更，请重新提交": "登录账号已变更，请返回后重试。"
        ]
        let fieldNames = ["email": "邮箱", "password": "密码", "nickname": "昵称", "gender": "性别",
                          "age": "年龄", "height": "身高", "weight": "体重", "current_weight": "当前体重",
                          "target_weight": "目标体重", "note": "备注", "content": "评论内容",
                          "check_in_date": "打卡日期", "photo": "照片", "amount": "金额"]
        switch status ?? 0 {
        case 401 where path.hasSuffix("/auth/login"):
            return .unauthorizedError("邮箱或密码不正确，请检查后重新登录。")
        case 401:
            return .unauthorizedError("登录已过期，请重新登录。")
        case 402:
            return .serverError(402, "账户可用余额不足，请核对金额。")
        case 403:
            return .serverError(403, detail.flatMap { recognized[$0] } ?? "你没有权限执行此操作，请确认登录账号。")
        case 404:
            return .serverError(404, "未找到这条记录，请返回列表刷新。")
        case 409:
            return .serverError(409, detail.flatMap { recognized[$0] } ?? "记录状态已变化，请刷新后重试。")
        case 413:
            return .validationError(path.hasSuffix("/photo/upload") ? "照片不能超过 5 MB，请选择更小的照片。" : "提交的内容太大，请缩小后重试。")
        case 415:
            return .validationError("照片格式不受支持，请重新选择照片。")
        case 400, 422:
            if let known = detail.flatMap({ recognized[$0] }) { return .validationError(known) }
            if path.hasSuffix("/photo/upload") { return .validationError("这张照片未能上传，请换一张照片后重试。") }
            if let issues = json?["detail"] as? [[String: Any]],
               let location = issues.first?["loc"] as? [Any],
               let field = location.compactMap({ $0 as? String }).last,
               let name = fieldNames[field] {
                return .validationError("请检查「" + name + "」的格式或取值后重试。")
            }
            return .validationError("提交的信息不符合要求，请检查页面中的输入后重试。")
        case 429:
            return .serverError(429, "操作太频繁，请稍等一会儿再试。")
        case 504:
            return .timeoutError("服务器响应超时，请稍后重试。")
        case 500...599:
            return .serverError(status ?? 500, "服务暂时不可用，请稍后重试。")
        default:
            return .unknownError("操作未完成，请稍后重试。")
        }
    }

    // MARK: - Helper Methods for Direct Response (no APIResponse wrapper)

    private func handleDirectResponse<T: Codable>(_ response: DataResponse<T, AFError>, completion: @escaping (Result<T, Error>) -> Void) {
        switch response.result {
        case .success(let value):
            completion(.success(value))
        case .failure(let error):
            completion(.failure(userFacingError(error, response: response.response, data: response.data, request: response.request)))
        }
    }
}
