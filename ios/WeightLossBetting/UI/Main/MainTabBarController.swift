import UIKit

class MainTabBarController: UITabBarController {
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        setupTabBar()
        setupViewControllers()
        
        // 全局监听导航通知，避免弹窗通知丢失
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleNavigationNotification(_:)),
            name: NSNotification.Name(rawValue: "navigateToNotificationType"),
            object: nil
        )
    }
    
    // MARK: - Global Notification Navigation
    @objc private func handleNavigationNotification(_ note: Notification) {
        print("🔵 [MainTabBar] 收到全局导航通知：\(note.name.rawValue)")
        guard let userInfo = note.userInfo as? [String: Any],
              let type = userInfo["type"] as? String,
              let planId = userInfo["relatedId"] as? String,
              !planId.isEmpty else {
            print("❌ [MainTabBar] 通知信息格式不正确")
            return
        }
        print("   - 类型：\(type)")
        
        // 处理计划相关通知，跳转到计划详情
        if ["invite", "double_check", "plan_active"].contains(type) {
            print("🚀 [MainTabBar] 开始导航到计划详情")
            DispatchQueue.main.async { [weak self] in
                guard let self = self else { return }
                // 容错方案1：切到计划tab正常跳转
                self.selectedIndex = 2
                if let plansNav = self.viewControllers?[2] as? UINavigationController {
                    plansNav.popToRootViewController(animated: false)
                    let detailVC = PlanDetailViewController(planId: planId)
                    plansNav.pushViewController(detailVC, animated: true)
                    print("✅ [MainTabBar] 方案1导航成功")
                    return
                }
                
                // 容错方案2：找最顶层的导航控制器直接push
                if let topNav = UIApplication.shared.keyWindow?.rootViewController as? UINavigationController ?? UIApplication.shared.keyWindow?.rootViewController?.navigationController {
                    let detailVC = PlanDetailViewController(planId: planId)
                    topNav.pushViewController(detailVC, animated: true)
                    print("✅ [MainTabBar] 方案2导航成功")
                    return
                }
                
                // 容错方案3：直接present详情页
                let detailVC = PlanDetailViewController(planId: planId)
                let nav = UINavigationController(rootViewController: detailVC)
                self.present(nav, animated: true)
                print("✅ [MainTabBar] 方案3导航成功")
            }
        }

        // 结算和争议通知需要进入结算页，展示最新状态并允许查看处理结果。
        if ["settlement", "dispute_updated"].contains(type) {
            print("🚀 [MainTabBar] 开始导航到结算页面")
            DispatchQueue.main.async { [weak self] in
                guard let self = self else { return }
                self.selectedIndex = 2
                let settlementVC = SettlementViewController(
                    planId: planId,
                    opponentName: "对手",
                    planTitle: "结算详情"
                )
                if let plansNav = self.viewControllers?[2] as? UINavigationController {
                    plansNav.popToRootViewController(animated: false)
                    plansNav.pushViewController(settlementVC, animated: true)
                } else {
                    self.present(UINavigationController(rootViewController: settlementVC), animated: true)
                }
            }
        }
    }
    
    deinit {
        NotificationCenter.default.removeObserver(self)
    }
    
    // MARK: - Setup
    
    private func setupTabBar() {
        tabBar.tintColor = AppTheme.Colors.primary
        tabBar.unselectedItemTintColor = AppTheme.Colors.secondaryLabel
        tabBar.backgroundColor = AppTheme.Colors.secondaryBackground
        
        // Add shadow
        tabBar.layer.shadowColor = UIColor.black.cgColor
        tabBar.layer.shadowOpacity = 0.1
        tabBar.layer.shadowOffset = CGSize(width: 0, height: -2)
        tabBar.layer.shadowRadius = 4
    }
    
    private func setupViewControllers() {
        // Home Tab
        let homeVC = HomeViewController()
        let homeNav = UINavigationController(rootViewController: homeVC)
        homeNav.tabBarItem = UITabBarItem(
            title: "首页",
            image: UIImage(systemName: "house"),
            selectedImage: UIImage(systemName: "house.fill")
        )
        
        // Coach Tab
        let coachVC = CoachViewController()
        let coachNav = UINavigationController(rootViewController: coachVC)
        coachNav.tabBarItem = UITabBarItem(
            title: "管家",
            image: UIImage(systemName: "heart.fill"),
            selectedImage: UIImage(systemName: "heart.fill")
        )
        
        // Plans Tab
        let plansVC = PlansViewController()
        let plansNav = UINavigationController(rootViewController: plansVC)
        plansNav.tabBarItem = UITabBarItem(
            title: "计划",
            image: UIImage(systemName: "list.bullet"),
            selectedImage: UIImage(systemName: "list.bullet")
        )
        
        // Profile Tab
        let profileVC = ProfileViewController()
        let profileNav = UINavigationController(rootViewController: profileVC)
        profileNav.tabBarItem = UITabBarItem(
            title: "我的",
            image: UIImage(systemName: "person"),
            selectedImage: UIImage(systemName: "person.fill")
        )
        
        viewControllers = [homeNav, coachNav, plansNav, profileNav]
    }
}

// MARK: - HomeViewController

class HomeViewController: UIViewController {

    private enum QuickActionStyle {
        case primary
        case outline
        case accent
    }
    
    // MARK: - UI Components
    
    private let scrollView: UIScrollView = {
        let scrollView = UIScrollView()
        scrollView.translatesAutoresizingMaskIntoConstraints = false
        return scrollView
    }()
    
    private let contentView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        return view
    }()
    
    private let welcomeLabel: UILabel = {
        let label = UILabel()
        label.text = "欢迎来到减肥对赌"
        label.font = .systemFont(ofSize: 28, weight: .bold)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let subtitleLabel: UILabel = {
        let label = UILabel()
        label.text = "和朋友一起挑战减肥目标"
        label.font = .systemFont(ofSize: 16)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let quickActionsStackView: UIStackView = {
        let stack = UIStackView()
        stack.axis = .vertical
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        return stack
    }()
    
    // 新增：统计卡片
    private let statsCardView: UIView = {
        let view = UIView()
        view.backgroundColor = AppTheme.Colors.primary.withAlphaComponent(0.12)
        view.layer.cornerRadius = 24
        view.applyShadow(style: AppTheme.Shadow.small())
        view.translatesAutoresizingMaskIntoConstraints = false
        return view
    }()

    private let statsTitleLabel: UILabel = {
        let label = UILabel()
        label.text = "计划概览"
        label.font = .systemFont(ofSize: 14, weight: .bold)
        label.textColor = AppTheme.Colors.label
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let checkInStatsLabel: UILabel = {
        let label = UILabel()
        label.text = "进行中的计划：--"
        label.font = .systemFont(ofSize: 15, weight: .medium)
        label.textColor = AppTheme.Colors.label
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let balanceStatsLabel: UILabel = {
        let label = UILabel()
        label.text = "钱包余额：¥--"
        label.font = .systemFont(ofSize: 15, weight: .medium)
        label.textColor = AppTheme.Colors.label
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let refreshButton: UIButton = {
        let button = UIButton(type: .system)
        button.setImage(UIImage(systemName: "arrow.clockwise"), for: .normal)
        button.tintColor = AppTheme.Colors.primaryDark
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        setupUI()
        setupQuickActions()
        setupStatsCard()
        loadStats()
    }
    
    // MARK: - Setup
    
    private func setupUI() {
        title = "首页"
        view.backgroundColor = AppTheme.Colors.background
        
        view.addSubview(scrollView)
        scrollView.addSubview(contentView)
        
        contentView.addSubview(welcomeLabel)
        contentView.addSubview(subtitleLabel)
        contentView.addSubview(statsCardView)
        contentView.addSubview(quickActionsStackView)
        
        NSLayoutConstraint.activate([
            scrollView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            scrollView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            scrollView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            scrollView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            
            contentView.topAnchor.constraint(equalTo: scrollView.topAnchor),
            contentView.leadingAnchor.constraint(equalTo: scrollView.leadingAnchor),
            contentView.trailingAnchor.constraint(equalTo: scrollView.trailingAnchor),
            contentView.bottomAnchor.constraint(equalTo: scrollView.bottomAnchor),
            contentView.widthAnchor.constraint(equalTo: scrollView.widthAnchor),
            
            welcomeLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 24),
            welcomeLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            welcomeLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            
            subtitleLabel.topAnchor.constraint(equalTo: welcomeLabel.bottomAnchor, constant: 8),
            subtitleLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            subtitleLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            
            // 统计卡片在副标题下方
            statsCardView.topAnchor.constraint(equalTo: subtitleLabel.bottomAnchor, constant: 20),
            statsCardView.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            statsCardView.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            statsCardView.heightAnchor.constraint(equalToConstant: 120),
            
            // 快速操作在统计卡片下方
            quickActionsStackView.topAnchor.constraint(equalTo: statsCardView.bottomAnchor, constant: 24),
            quickActionsStackView.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            quickActionsStackView.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            quickActionsStackView.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -24)
        ])
    }
    
    private func setupStatsCard() {
        // 统计卡片的子视图添加和内部布局
        statsCardView.addSubview(statsTitleLabel)
        statsCardView.addSubview(checkInStatsLabel)
        statsCardView.addSubview(balanceStatsLabel)
        statsCardView.addSubview(refreshButton)
        
        NSLayoutConstraint.activate([
            statsTitleLabel.topAnchor.constraint(equalTo: statsCardView.topAnchor, constant: 16),
            statsTitleLabel.leadingAnchor.constraint(equalTo: statsCardView.leadingAnchor, constant: 16),

            checkInStatsLabel.topAnchor.constraint(equalTo: statsTitleLabel.bottomAnchor, constant: 10),
            checkInStatsLabel.leadingAnchor.constraint(equalTo: statsCardView.leadingAnchor, constant: 16),
            
            balanceStatsLabel.topAnchor.constraint(equalTo: checkInStatsLabel.bottomAnchor, constant: 12),
            balanceStatsLabel.leadingAnchor.constraint(equalTo: statsCardView.leadingAnchor, constant: 16),
            balanceStatsLabel.bottomAnchor.constraint(equalTo: statsCardView.bottomAnchor, constant: -16),
            
            refreshButton.topAnchor.constraint(equalTo: statsCardView.topAnchor, constant: 12),
            refreshButton.trailingAnchor.constraint(equalTo: statsCardView.trailingAnchor, constant: -12),
            refreshButton.widthAnchor.constraint(equalToConstant: 32),
            refreshButton.heightAnchor.constraint(equalToConstant: 32)
        ])
        
        refreshButton.addTarget(self, action: #selector(refreshStatsTapped), for: .touchUpInside)
    }
    
    private func loadStats() {
        guard let userId = AuthRepository.shared.getCurrentUserId() else {
            return
        }
        
        // 加载打卡统计
        loadCheckInStats(userId: userId)
        
        // 加载钱包余额
        loadBalance(userId: userId)
    }
    
    private func loadCheckInStats(userId: String) {
        APIService.shared.getUserBettingPlans(userId: userId, status: "active") { [weak self] result in
            DispatchQueue.main.async {
                switch result {
                case .success(let plans):
                    self?.checkInStatsLabel.text = "进行中的计划：\(plans.filter { $0.status == .active }.count)"
                    
                case .failure:
                    self?.checkInStatsLabel.text = "计划数量暂时无法加载，可点刷新。"
                }
            }
        }
    }
    
    private func loadBalance(userId: String) {
        APIService.shared.getBalance(userId: userId) { [weak self] result in
            DispatchQueue.main.async {
                switch result {
                case .success(let balance):
                    self?.balanceStatsLabel.text = String(format: "钱包余额：¥%.2f", balance.availableBalance)
                case .failure:
                    self?.balanceStatsLabel.text = "钱包余额：--"
                }
            }
        }
    }
    
    @objc private func refreshStatsTapped() {
        loadStats()
    }
    
    private func setupQuickActions() {
        let actions: [(title: String, subtitle: String, icon: String, action: Selector, style: QuickActionStyle)] = [
            ("创建计划", "发起新的减肥挑战", "plus.circle.fill", #selector(createPlanTapped), .primary),
            ("我的计划", "查看所有对赌计划", "list.bullet", #selector(myPlansTapped), .outline),
            ("每日打卡", "记录今天的体重", "checkmark.circle.fill", #selector(checkInTapped), .accent)
            // 隐藏：我的勋章功能
            // ("我的勋章", "查看获得的成就", "star.fill", #selector(badgesTapped))
        ]
        
        for action in actions {
            let button = createQuickActionButton(
                title: action.title,
                subtitle: action.subtitle,
                icon: action.icon,
                action: action.action,
                style: action.style
            )
            quickActionsStackView.addArrangedSubview(button)
        }
    }
    
    private func createQuickActionButton(title: String, subtitle: String, icon: String, action: Selector, style: QuickActionStyle) -> UIButton {
        let button = UIButton(type: .system)
        button.accessibilityLabel = title
        button.accessibilityHint = subtitle
        button.layer.cornerRadius = 20
        button.applyShadow(style: AppTheme.Shadow.small())
        button.contentHorizontalAlignment = .left
        button.addTarget(self, action: action, for: .touchUpInside)

        let foregroundColor: UIColor
        let secondaryColor: UIColor
        switch style {
        case .primary:
            button.backgroundColor = AppTheme.Colors.primary
            foregroundColor = .white
            secondaryColor = UIColor.white.withAlphaComponent(0.82)
        case .outline:
            button.backgroundColor = AppTheme.Colors.secondaryBackground
            button.layer.borderWidth = 1
            button.layer.borderColor = AppTheme.Colors.primary.cgColor
            foregroundColor = AppTheme.Colors.primaryDark
            secondaryColor = AppTheme.Colors.secondaryLabel
        case .accent:
            button.backgroundColor = AppTheme.Colors.accent.withAlphaComponent(0.08)
            button.layer.borderWidth = 1
            button.layer.borderColor = AppTheme.Colors.accent.cgColor
            foregroundColor = AppTheme.Colors.accent
            secondaryColor = AppTheme.Colors.secondaryLabel
        }
        
        let iconImageView = UIImageView(image: UIImage(systemName: icon))
        iconImageView.tintColor = foregroundColor
        iconImageView.contentMode = .scaleAspectFit
        iconImageView.translatesAutoresizingMaskIntoConstraints = false
        
        let titleLabel = UILabel()
        titleLabel.text = title
        titleLabel.font = .boldSystemFont(ofSize: 16)
        titleLabel.textColor = foregroundColor
        titleLabel.translatesAutoresizingMaskIntoConstraints = false
        
        let subtitleLabel = UILabel()
        subtitleLabel.text = subtitle
        subtitleLabel.font = .systemFont(ofSize: 14)
        subtitleLabel.textColor = secondaryColor
        subtitleLabel.translatesAutoresizingMaskIntoConstraints = false
        
        let chevronImageView = UIImageView(image: UIImage(systemName: "chevron.right"))
        chevronImageView.tintColor = style == .primary ? secondaryColor : AppTheme.Colors.tertiaryLabel
        chevronImageView.contentMode = .scaleAspectFit
        chevronImageView.translatesAutoresizingMaskIntoConstraints = false
        
        button.addSubview(iconImageView)
        button.addSubview(titleLabel)
        button.addSubview(subtitleLabel)
        button.addSubview(chevronImageView)
        
        NSLayoutConstraint.activate([
            button.heightAnchor.constraint(equalToConstant: 88),
            
            iconImageView.leadingAnchor.constraint(equalTo: button.leadingAnchor, constant: 16),
            iconImageView.centerYAnchor.constraint(equalTo: button.centerYAnchor),
            iconImageView.widthAnchor.constraint(equalToConstant: 32),
            iconImageView.heightAnchor.constraint(equalToConstant: 32),
            
            titleLabel.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor, constant: 16),
            titleLabel.topAnchor.constraint(equalTo: button.topAnchor, constant: 20),
            
            subtitleLabel.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor, constant: 16),
            subtitleLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 4),
            
            chevronImageView.trailingAnchor.constraint(equalTo: button.trailingAnchor, constant: -16),
            chevronImageView.centerYAnchor.constraint(equalTo: button.centerYAnchor),
            chevronImageView.widthAnchor.constraint(equalToConstant: 12),
            chevronImageView.heightAnchor.constraint(equalToConstant: 20)
        ])
        
        return button
    }
    
    // MARK: - Actions
    
    @objc private func createPlanTapped() {
        let createPlanVC = CreatePlanViewController()
        navigationController?.pushViewController(createPlanVC, animated: true)
    }
    
    @objc private func myPlansTapped() {
        tabBarController?.selectedIndex = 2 // Switch to Plans tab (index 2)
    }
    
    private var isLoadingCheckInPlans = false

    @objc private func checkInTapped() {
        guard !isLoadingCheckInPlans else { return }
        guard let userId = AuthRepository.shared.getCurrentUserId() else {
            showAlert(message: "请先登录，再记录体重。")
            return
        }
        isLoadingCheckInPlans = true
        APIService.shared.getUserBettingPlans(userId: userId, status: "active") { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                guard self.canShowCheckInResult(userId: userId) else {
                    self.isLoadingCheckInPlans = false
                    return
                }
                switch result {
                case .success(let plans):
                    let today = Date()
                    let active = plans.filter { $0.status == .active }
                    let eligible = active.filter { today >= $0.startDate && today <= $0.endDate }
                    guard !eligible.isEmpty else {
                        self.isLoadingCheckInPlans = false
                        self.showCheckInStatus(
                            title: "今天没有可打卡的计划",
                            message: active.isEmpty ? "可以先创建计划或接受好友邀请。" : "进行中的计划不在今天的打卡日期范围内。"
                        )
                        return
                    }

                    let dayFormatter = DateFormatter()
                    dayFormatter.dateFormat = "yyyy-MM-dd"
                    let todayString = dayFormatter.string(from: today)
                    var checked = Set<String>()
                    var unavailable = Set<String>()
                    let group = DispatchGroup()
                    for plan in eligible {
                        group.enter()
                        APIService.shared.getCheckInHistory(planId: plan.id, userId: userId) { result in
                            DispatchQueue.main.async {
                                defer { group.leave() }
                                switch result {
                                case .success(let history):
                                    if history.contains(where: { $0.userId == userId && dayFormatter.string(from: $0.checkInDate) == todayString }) {
                                        checked.insert(plan.id)
                                    }
                                case .failure:
                                    unavailable.insert(plan.id)
                                }
                            }
                        }
                    }
                    group.notify(queue: .main) {
                        self.isLoadingCheckInPlans = false
                        guard self.canShowCheckInResult(userId: userId) else { return }
                        self.presentCheckInOptions(eligible, checked: checked, unavailable: unavailable)
                    }
                case .failure(let error):
                    self.isLoadingCheckInPlans = false
                    self.showCheckInStatus(title: "无法加载打卡计划", message: error.localizedDescription)
                }
            }
        }
    }

    private func canShowCheckInResult(userId: String) -> Bool {
        AuthRepository.shared.getCurrentUserId() == userId &&
            viewIfLoaded?.window != nil && navigationController?.topViewController === self && presentedViewController == nil
    }

    private func presentCheckInOptions(_ plans: [BettingPlan], checked: Set<String>, unavailable: Set<String>) {
        let available = plans.filter { !checked.contains($0.id) && !unavailable.contains($0.id) }
        let unavailableNames = plans.filter { unavailable.contains($0.id) }.map(\.checkInDisplayName)
        guard !available.isEmpty else {
            if unavailable.isEmpty {
                showCheckInStatus(title: "今日已打卡", message: "今天可打卡的计划都已经记录。")
            } else {
                showCheckInStatus(title: "暂时无法确认打卡状态", message: "未能核对：\(unavailableNames.joined(separator: "、"))。请稍后从首页重试。")
            }
            return
        }
        if available.count == 1, unavailable.isEmpty, let plan = available.first {
            navigateToCheckIn(plan: plan)
            return
        }
        let message = unavailableNames.isEmpty ? "请选择今天要记录体重的计划。" :
            "暂时无法核对：\(unavailableNames.joined(separator: "、"))。以下计划仍可打卡。"
        let alert = UIAlertController(title: "选择打卡计划", message: message, preferredStyle: .alert)
        for plan in available {
            alert.addAction(UIAlertAction(title: plan.checkInDisplayName, style: .default) { [weak self] _ in
                self?.navigateToCheckIn(plan: plan)
            })
        }
        alert.addAction(UIAlertAction(title: "取消", style: .cancel))
        present(alert, animated: true)
    }

    private func showCheckInStatus(title: String, message: String) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }

    private func navigateToCheckIn(plan: BettingPlan) {
        guard let tabs = tabBarController,
              let plansNav = tabs.viewControllers?[2] as? UINavigationController else { return }
        tabs.selectedIndex = 2
        plansNav.pushViewController(CheckInViewController(plan: plan), animated: true)
    }

    @objc private func badgesTapped() {
        guard let userId = AuthRepository.shared.getCurrentUserId() else {
            return
        }
        let badgesVC = BadgesViewController(userId: userId)
        navigationController?.pushViewController(badgesVC, animated: true)
    }
    
    // MARK: - Helper
    
    private func showAlert(message: String) {
        let alert = UIAlertController(title: "错误", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }
}
