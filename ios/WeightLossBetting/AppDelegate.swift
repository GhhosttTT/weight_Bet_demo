import UIKit
import UserNotifications
import IQKeyboardManagerSwift
import GoogleSignIn
import StripePaymentSheet

enum AppLanguage {
    private static let userKey = "user_language"
    private static let automaticKey = "automatic_language"

    static var hasUserOverride: Bool { UserDefaults.standard.string(forKey: userKey) != nil }

    static var current: String {
        if let user = UserDefaults.standard.string(forKey: userKey) { return user }
        if let automatic = UserDefaults.standard.string(forKey: automaticKey) { return automatic }
        let preferred = Locale.preferredLanguages.first?.lowercased() ?? "zh"
        return preferred.hasPrefix("en") ? "en-US" : "zh-CN"
    }

    static func setAutomatic(_ language: String) {
        guard !hasUserOverride, ["zh-CN", "en-US"].contains(language) else { return }
        UserDefaults.standard.set(language, forKey: automaticKey)
    }

    static func setUser(_ language: String?) {
        if let language, ["zh-CN", "en-US"].contains(language) {
            UserDefaults.standard.set(language, forKey: userKey)
        } else {
            UserDefaults.standard.removeObject(forKey: userKey)
        }
    }
}

struct LocaleConfigResponse: Codable {
    let language: String
    let source: String
    let country: String?
}

enum GoogleSignInConfiguration {
    static var clientID: String? {
        guard let value = Bundle.main.object(forInfoDictionaryKey: "GIDClientID") as? String else { return nil }
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !trimmed.contains("$("), !trimmed.hasPrefix("YOUR_") else { return nil }
        guard trimmed.range(of: "^[0-9]+-[a-z0-9-]+\\.apps\\.googleusercontent\\.com$", options: .regularExpression) != nil else { return nil }
        return trimmed
    }

    static var expectedReversedClientID: String? {
        guard let clientID = clientID,
              let suffixRange = clientID.range(of: ".apps.googleusercontent.com") else { return nil }
        let numericClientID = String(clientID[..<suffixRange.lowerBound])
        return "com.googleusercontent.apps.\(numericClientID)"
    }

    static var hasCallbackScheme: Bool {
        guard let expectedScheme = expectedReversedClientID else { return false }
        guard let types = Bundle.main.object(forInfoDictionaryKey: "CFBundleURLTypes") as? [[String: Any]] else { return false }
        return types
            .compactMap { $0["CFBundleURLSchemes"] as? [String] }
            .flatMap { $0 }
            .contains { scheme in
                let value = scheme.trimmingCharacters(in: .whitespacesAndNewlines)
                return value == expectedScheme
            }
    }

    static var isConfigured: Bool { clientID != nil && hasCallbackScheme }
}

@main
class AppDelegate: UIResponder, UIApplicationDelegate {

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        print("🚀 [AppDelegate] application:didFinishLaunchingWithOptions called")
        
        // CoreData 已禁用，移除相关初始化
        // _ = CoreDataManager.shared.persistentContainer
        // Configure IQKeyboardManager
        IQKeyboardManager.shared.enable = true
        IQKeyboardManager.shared.enableAutoToolbar = true
        IQKeyboardManager.shared.shouldResignOnTouchOutside = true

        configureGoogleSignIn()

        if let publishableKey = Bundle.main.object(forInfoDictionaryKey: "StripePublishableKey") as? String,
           !publishableKey.isEmpty,
           !publishableKey.contains("$(") {
            STPAPIClient.shared.publishableKey = publishableKey
        }

        if !AppLanguage.hasUserOverride {
            APIService.shared.fetchLocale { result in
                if case .success(let locale) = result {
                    AppLanguage.setAutomatic(locale.language)
                }
            }
        }
        
        print("✅ [AppDelegate] IQKeyboardManager configured")
        
        // Configure APNs
        configureAPNs(application)
        
        // Retry registering any pending device token saved from previous failures
        Task {
            await NotificationService.shared.retryPendingTokenRegistration()
        }

        // Check if app was launched from notification
        if let notification = launchOptions?[.remoteNotification] as? [String: Any] {
            handleLaunchFromNotification(notification)
        }
        
        // If user already logged in at cold start, check pending actions once
        if AuthRepository.shared.isLoggedIn() {
            Task {
                PendingActionsService.shared.checkAndHandlePendingActions()
            }
        }

        print("✅ [AppDelegate] didFinishLaunchingWithOptions completed")
        return true
    }

    private func configureGoogleSignIn() {
        guard let clientID = GoogleSignInConfiguration.clientID,
              GoogleSignInConfiguration.hasCallbackScheme else {
            print("ℹ️ Google Sign-In 未完整配置，登录按钮将保持禁用")
            return
        }
        GIDSignIn.sharedInstance.configuration = GIDConfiguration(clientID: clientID)
        print("✅ Google Sign-In configured")
    }
    
    // MARK: - APNs Configuration
    
    private func configureAPNs(_ application: UIApplication) {
        // Set notification center delegate
        UNUserNotificationCenter.current().delegate = self
        
        // Don't request permissions immediately on app launch
        // Permissions will be requested after login or at appropriate times
        // This provides better user experience and context
        print("✅ APNs delegate configured")
    }
    
    private func handleLaunchFromNotification(_ userInfo: [String: Any]) {
        print("🚀 App launched from notification")
        
        // Delay handling to ensure app is fully initialized
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            NotificationCenter.default.post(
                name: .didTapNotification,
                object: nil,
                userInfo: userInfo
            )
        }
    }

    // MARK: UISceneSession Lifecycle

    func application(_ application: UIApplication, configurationForConnecting connectingSceneSession: UISceneSession, options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        print("🎬 [AppDelegate] configurationForConnecting called")
        print("   - Session role: \(connectingSceneSession.role.rawValue)")
        print("   - Options: \(options)")
        let config = UISceneConfiguration(name: "Default Configuration", sessionRole: connectingSceneSession.role)
        print("   - Created configuration: \(config)")
        return config
    }

    func application(_ application: UIApplication, didDiscardSceneSessions sceneSessions: Set<UISceneSession>) {
        print("🗑️ [AppDelegate] didDiscardSceneSessions: \(sceneSessions.count) sessions")
    }
    
    // MARK: - URL Handling

    func application(_ app: UIApplication, open url: URL, options: [UIApplication.OpenURLOptionsKey : Any] = [:]) -> Bool {
        return GIDSignIn.sharedInstance.handle(url)
    }

    // MARK: - Remote Notifications
    
    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        print("✅ Successfully registered for remote notifications")
        
        // Register device token with backend
        NotificationService.shared.setDeviceToken(deviceToken)
    }
    
    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        print("❌ Failed to register for remote notifications: \(error.localizedDescription)")
    }
    
    // Handle notification when app is in background
    func application(_ application: UIApplication,
                    didReceiveRemoteNotification userInfo: [AnyHashable: Any],
                    fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void) {
        print("📬 Received remote notification in background")
        
        // Handle the notification
        if let type = userInfo["type"] as? String {
            print("Notification type: \(type)")
        }
        
        completionHandler(.newData)
    }
}

// MARK: - UNUserNotificationCenterDelegate

extension AppDelegate: UNUserNotificationCenterDelegate {
    // Handle notification when app is in foreground
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        print("📬 Received notification while app is in foreground")
        
        // Handle the notification
        NotificationService.shared.handleNotification(notification)
        
        // Show notification banner and play sound even when app is in foreground
        if #available(iOS 14.0, *) {
            completionHandler([.banner, .sound, .badge])
        } else {
            completionHandler([.alert, .sound, .badge])
        }
    }
    
    // Handle notification tap
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        print("👆 User tapped on notification")
        
        // Handle notification response
        NotificationService.shared.handleNotificationResponse(response)
        
        completionHandler()
    }
}
