import Foundation
import Security

final class KeychainManager: @unchecked Sendable {
    static let shared = KeychainManager()
    
    private let serviceName = "com.weightlossbetting.app"
    private let accessTokenKey = "accessToken"
    private let refreshTokenKey = "refreshToken"
#if targetEnvironment(simulator)
    private let simulatorFallbackPrefix = "simulator.keychain."
#endif
    
    private init() {}
    
    // MARK: - Access Token
    
    func saveAccessToken(_ token: String) {
        save(token, forKey: accessTokenKey)
    }
    
    func getAccessToken() -> String? {
        return get(forKey: accessTokenKey)
    }
    
    func deleteAccessToken() {
        delete(forKey: accessTokenKey)
    }
    
    // MARK: - Refresh Token
    
    func saveRefreshToken(_ token: String) {
        save(token, forKey: refreshTokenKey)
    }
    
    func getRefreshToken() -> String? {
        return get(forKey: refreshTokenKey)
    }
    
    func deleteRefreshToken() {
        delete(forKey: refreshTokenKey)
    }
    
    // MARK: - Generic Keychain Operations
    
    private func save(_ value: String, forKey key: String) {
        guard let data = value.data(using: .utf8) else { return }
        
        // Delete any existing item
        delete(forKey: key)
        
        // Create query
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceName,
            kSecAttrAccount as String: key,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock
        ]
        
        // Add item to keychain
        let status = SecItemAdd(query as CFDictionary, nil)
        
        if status != errSecSuccess {
            print("Error saving to keychain: \(status)")
#if targetEnvironment(simulator)
            // Some simulator runtimes reject generic-password writes without a
            // keychain entitlement. Keep local UI/API testing functional while
            // leaving device and production storage on Keychain only.
            UserDefaults.standard.set(value, forKey: simulatorFallbackPrefix + key)
#endif
        }
    }
    
    private func get(forKey key: String) -> String? {
        // Create query
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceName,
            kSecAttrAccount as String: key,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        
        // Fetch item from keychain
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        
        if status == errSecSuccess,
           let data = result as? Data,
           let value = String(data: data, encoding: .utf8) {
            return value
        }
#if targetEnvironment(simulator)
        return UserDefaults.standard.string(forKey: simulatorFallbackPrefix + key)
#else
        return nil
#endif
    }
    
    private func delete(forKey key: String) {
        // Create query
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceName,
            kSecAttrAccount as String: key
        ]
        
        // Delete item from keychain
        SecItemDelete(query as CFDictionary)
#if targetEnvironment(simulator)
        UserDefaults.standard.removeObject(forKey: simulatorFallbackPrefix + key)
#endif
    }
    
    // MARK: - Clear All
    
    func clearAll() {
        deleteAccessToken()
        deleteRefreshToken()
    }
}
