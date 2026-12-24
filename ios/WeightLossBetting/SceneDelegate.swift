import UIKit
import UserNotifications
import GoogleSignIn

class SceneDelegate: UIResponder, UIWindowSceneDelegate {

    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = (scene as? UIWindowScene) else { 
            print("❌ Failed to get window scene")
            return 
        }
        
        AppTheme.apply()
        print("✅ Got window scene: \(windowScene)")
        window = UIWindow(windowScene: windowScene)
        window?.backgroundColor = AppTheme.Colors.background
        window?.overrideUserInterfaceStyle = .light
        
        // Check if user is already logged in
        let authRepository = AuthRepository.shared
        print("🎯 AuthRepository isLoggedIn(): \(authRepository.isLoggedIn())")
        print("🎯 Access Token present: \(authRepository.getAccessToken() != nil)")
        
        let rootViewController: UIViewController

        if let activity = connectionOptions.userActivities.first,
           let url = activity.webpageURL {
            handleIncomingURL(url)
        }
        
        if UserDefaults.standard.string(forKey: "growth_handoff_code") != nil {
            rootViewController = UINavigationController(rootViewController: RegisterViewController())
        } else if authRepository.isLoggedIn() {
            // User is logged in, show main screen
            print("🎯 Showing MainTabBarController")
            rootViewController = MainTabBarController()
        } else {
            // User is not logged in, show login screen
            print("🎯 Showing LoginViewController")
            let loginVC = LoginViewController()
            rootViewController = UINavigationController(rootViewController: loginVC)
        }
        
        print("🎯 Setting root view controller: \(rootViewController)")
        window?.rootViewController = rootViewController
        print("🎯 Calling makeKeyAndVisible()")
        window?.makeKeyAndVisible()
        print("🎯 Window isKeyWindow: \(window?.isKeyWindow ?? false)")
        print("🎯 Window frame: \(window?.frame ?? .zero)")
        print("🎯 Root view controller view frame: \(rootViewController.view.frame)")
        print("🎯 Window visible: \(window?.isHidden ?? true)")
        
        // Setup notification navigation coordinator
        NotificationNavigationCoordinator.shared.setWindow(window)
        
        // Listen for session expiration
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleSessionExpired(_:)),
            name: NSNotification.Name("UserSessionExpired"),
            object: nil
        )
        
        // Handle notification if app was launched from notification
        if let notificationResponse = connectionOptions.notificationResponse {
            handleNotificationResponse(notificationResponse)
        }

        if let urlContext = connectionOptions.urlContexts.first {
            handleIncomingURL(urlContext.url)
            presentHandoffRegistrationIfNeeded()
        }
        
        print("✅ Scene setup completed")
    }
    
    @objc private func handleSessionExpired(_ notification: Notification) {
        guard let generation = notification.userInfo?["generation"] as? UUID else { return }
        DispatchQueue.main.async { [weak self] in
            guard AuthRepository.shared.isLoggedOutGeneration(generation) else { return }
            let loginVC = LoginViewController()
            let navController = UINavigationController(rootViewController: loginVC)
            self?.window?.rootViewController = navController
            
            // Show alert
            let alert = UIAlertController(
                title: "登录已过期",
                message: "您的登录已过期，请重新登录。",
                preferredStyle: .alert
            )
            alert.addAction(UIAlertAction(title: "确定", style: .default))
            navController.present(alert, animated: true)
        }
    }
    
    private func handleNotificationResponse(_ response: UNNotificationResponse) {
        let userInfo = response.notification.request.content.userInfo
        
        guard let type = userInfo["type"] as? String else {
            return
        }
        
        let relatedId = userInfo["relatedId"] as? String
        
        print("🚀 Handling notification response from launch - Type: \(type), ID: \(relatedId ?? "none")")
        
        // Delay to ensure UI is ready
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            NotificationCenter.default.post(
                name: .didTapNotification,
                object: nil,
                userInfo: [
                    "type": type,
                    "relatedId": relatedId as Any
                ]
            )
        }
    }

    func sceneDidDisconnect(_ scene: UIScene) {
    }

    func sceneDidBecomeActive(_ scene: UIScene) {
    }

    func sceneWillResignActive(_ scene: UIScene) {
    }

    func sceneWillEnterForeground(_ scene: UIScene) {
        // Called as the scene transitions from the background to the foreground.
        // Check pending actions if user is logged in
        if AuthRepository.shared.isLoggedIn() {
            PendingActionsService.shared.checkAndHandlePendingActions()
        }
    }

    func sceneDidEnterBackground(_ scene: UIScene) {
        CoreDataManager.shared.saveContext()
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        guard let url = URLContexts.first?.url else { return }
        if !GIDSignIn.sharedInstance.handle(url) {
            handleIncomingURL(url)
            presentHandoffRegistrationIfNeeded()
        }
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        guard userActivity.activityType == NSUserActivityTypeBrowsingWeb,
              let url = userActivity.webpageURL else { return }
        handleIncomingURL(url)
        presentHandoffRegistrationIfNeeded()
    }

    private func presentHandoffRegistrationIfNeeded() {
        guard UserDefaults.standard.string(forKey: "growth_handoff_code") != nil,
              let window else { return }
        if let navigationController = window.rootViewController as? UINavigationController,
           navigationController.viewControllers.first is RegisterViewController {
            return
        }
        DispatchQueue.main.async {
            window.rootViewController = UINavigationController(rootViewController: RegisterViewController())
        }
    }

    private func handleIncomingURL(_ url: URL) {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.path == "/register" else { return }
        if let referral = components.queryItems?.first(where: { $0.name == "ref" })?.value,
           !referral.isEmpty {
            UserDefaults.standard.set(referral, forKey: "growth_referral_code")
        }
        let items = components.queryItems ?? []
        UserDefaults.standard.set(items.first(where: { $0.name == "utm_source" })?.value ?? "ios_register", forKey: "growth_source")
        if let campaign = items.first(where: { $0.name == "utm_campaign" })?.value {
            UserDefaults.standard.set(campaign, forKey: "growth_campaign")
        }
        if let handoff = items.first(where: { $0.name == "handoff" })?.value, !handoff.isEmpty {
            UserDefaults.standard.set(handoff, forKey: "growth_handoff_code")
        }
    }
}
