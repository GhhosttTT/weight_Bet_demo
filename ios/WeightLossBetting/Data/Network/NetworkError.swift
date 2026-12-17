import Foundation

// MARK: - Network Result

enum NetworkResult<T> {
    case success(T)
    case failure(NetworkError)
    case loading
}

// MARK: - Network Error

enum NetworkError: LocalizedError {
    case networkError(String)
    case serverError(Int, String)
    case unauthorizedError(String)
    case validationError(String)
    case timeoutError(String)
    case unknownError(String)
    
    var errorDescription: String? {
        switch self {
        case .networkError(let message):
            return message
        case .serverError(_, let message):
            return message
        case .unauthorizedError(let message):
            return message
        case .validationError(let message):
            return message
        case .timeoutError(let message):
            return message
        case .unknownError(let message):
            return message
        }
    }
    
    var isUnauthorized: Bool {
        if case .unauthorizedError = self {
            return true
        }
        return false
    }
}

// MARK: - Error Response Model

struct ErrorResponse: Codable {
    let error: String?
    let message: String?
    let detail: String?
    let statusCode: Int?
    
    enum CodingKeys: String, CodingKey {
        case error, message, detail
        case statusCode = "status_code"
    }
}


enum CheckInWriteError: LocalizedError {
    case alreadyRecorded
    case planEnded

    var errorDescription: String? {
        switch self {
        case .alreadyRecorded: return "今天已经打卡，可在打卡历史查看记录。"
        case .planEnded: return "计划已到期，不能补写打卡。"
        }
    }
}
