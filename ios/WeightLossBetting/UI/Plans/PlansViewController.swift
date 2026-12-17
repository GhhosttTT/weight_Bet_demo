import UIKit

class PlansViewController: UIViewController {
    
    // MARK: - Properties
    
    private let viewModel = PlanListViewModel()
    var isCreationRecheck = false
    private var tableView: UITableView!
    private var refreshControl: UIRefreshControl!
    private var filterSegmentedControl: UISegmentedControl!
    private var emptyStateLabel: UILabel!
    private var loadingIndicator: UIActivityIndicatorView!
    private var createFloatingButton: UIButton!
    
    private var userId: String? {
        return AuthRepository.shared.getCurrentUserId()
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        title = "我的对赌计划"
        view.backgroundColor = AppTheme.Colors.background
        
        // Listen for navigation requests from notifications
        print("🔵 [PlansVC] 正在注册监听通知：navigateToNotificationType")
        // 导航通知已移到MainTabBarController全局监听，避免丢失
        print("✅ [PlansVC] 通知监听器已注册")

        setupUI()
        setupBindings()
        loadPlans()
    }
    
    deinit {
        NotificationCenter.default.removeObserver(self, name: .navigateToNotificationType, object: nil)
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        // Refresh plans when returning to this screen
        loadPlans(forceRefresh: true)
    }
    
    // MARK: - Setup
    
    private func setupUI() {
        // Filter segmented control
        filterSegmentedControl = UISegmentedControl(items: ["全部", "待接受", "进行中", "已完成"])
        filterSegmentedControl.selectedSegmentIndex = 0
        filterSegmentedControl.addTarget(self, action: #selector(filterChanged), for: .valueChanged)
        filterSegmentedControl.selectedSegmentTintColor = AppTheme.Colors.primary
        filterSegmentedControl.setTitleTextAttributes([
            .foregroundColor: AppTheme.Colors.label,
            .font: AppTheme.Fonts.caption1()
        ], for: .normal)
        filterSegmentedControl.setTitleTextAttributes([
            .foregroundColor: UIColor.white,
            .font: AppTheme.Fonts.caption1()
        ], for: .selected)
        filterSegmentedControl.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(filterSegmentedControl)
        
        // Table view
        tableView = UITableView(frame: .zero, style: .plain)
        tableView.delegate = self
        tableView.dataSource = self
        tableView.register(PlanCell.self, forCellReuseIdentifier: "PlanCell")
        tableView.rowHeight = UITableView.automaticDimension
        tableView.estimatedRowHeight = 120
        tableView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(tableView)
        tableView.backgroundColor = AppTheme.Colors.background
        tableView.separatorStyle = .none
        tableView.contentInset = UIEdgeInsets(top: 8, left: 0, bottom: 88, right: 0)
        
        // Refresh control
        refreshControl = UIRefreshControl()
        refreshControl.addTarget(self, action: #selector(handleRefresh), for: .valueChanged)
        tableView.refreshControl = refreshControl
        
        // Empty state label
        emptyStateLabel = UILabel()
        emptyStateLabel.text = isCreationRecheck
            ? "暂时没有可显示的计划，尚不能确认刚才的提交结果。"
            : "还没有计划\n创建一个轻量挑战，和朋友一起坚持"
        emptyStateLabel.textAlignment = .center
        emptyStateLabel.textColor = AppTheme.Colors.secondaryLabel
        emptyStateLabel.font = AppTheme.Fonts.callout()
        emptyStateLabel.numberOfLines = 0
        emptyStateLabel.isHidden = true
        emptyStateLabel.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(emptyStateLabel)
        
        // Loading indicator
        loadingIndicator = UIActivityIndicatorView(style: .large)
        loadingIndicator.hidesWhenStopped = true
        loadingIndicator.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(loadingIndicator)
        
        // 与 Android FAB 对齐：页面右下角固定创建入口。
        createFloatingButton = UIButton(type: .system)
        createFloatingButton.translatesAutoresizingMaskIntoConstraints = false
        createFloatingButton.setImage(UIImage(systemName: "plus"), for: .normal)
        createFloatingButton.tintColor = .white
        createFloatingButton.backgroundColor = AppTheme.Colors.primary
        createFloatingButton.layer.cornerRadius = 28
        createFloatingButton.layer.shadowColor = UIColor.black.cgColor
        createFloatingButton.layer.shadowOpacity = 0.16
        createFloatingButton.layer.shadowOffset = CGSize(width: 0, height: 3)
        createFloatingButton.layer.shadowRadius = 6
        createFloatingButton.addTarget(self, action: #selector(createPlanTapped), for: .touchUpInside)
        view.addSubview(createFloatingButton)
        createFloatingButton.isHidden = isCreationRecheck
        tableView.allowsSelection = !isCreationRecheck
        
        // Layout
        NSLayoutConstraint.activate([
            filterSegmentedControl.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 8),
            filterSegmentedControl.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 16),
            filterSegmentedControl.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -16),
            
            tableView.topAnchor.constraint(equalTo: filterSegmentedControl.bottomAnchor, constant: 8),
            tableView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            tableView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            tableView.bottomAnchor.constraint(equalTo: view.bottomAnchor),

            createFloatingButton.widthAnchor.constraint(equalToConstant: 56),
            createFloatingButton.heightAnchor.constraint(equalToConstant: 56),
            createFloatingButton.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -16),
            createFloatingButton.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -16),
            
            emptyStateLabel.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            emptyStateLabel.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            
            loadingIndicator.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            loadingIndicator.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
    }
    
    private func setupBindings() {
        viewModel.onPlansUpdated = { [weak self] in
            self?.tableView.reloadData()
            self?.updateEmptyState()
        }
        
        viewModel.onError = { [weak self] message in
            self?.showError(message)
        }
        
        viewModel.onLoadingChanged = { [weak self] isLoading in
            if isLoading {
                self?.loadingIndicator.startAnimating()
            } else {
                self?.loadingIndicator.stopAnimating()
                self?.refreshControl.endRefreshing()
            }
        }
    }
    
    // MARK: - Actions
    
    @objc private func filterChanged() {
        let status: PlanStatus?
        switch filterSegmentedControl.selectedSegmentIndex {
        case 1: status = .pending
        case 2: status = .active
        case 3: status = .completed
        default: status = nil
        }
        viewModel.filterPlans(by: status)
    }
    
    @objc private func handleRefresh() {
        loadPlans(forceRefresh: true)
    }
    
    @objc private func createPlanTapped() {
        let createVC = CreatePlanViewController()
        let navController = UINavigationController(rootViewController: createVC)
        present(navController, animated: true)
    }
    
    // MARK: - Private Methods
    
    private func loadPlans(forceRefresh: Bool = false) {
        guard let currentUserId = userId, !currentUserId.isEmpty else {
            print("❌ [PlansVC] User ID is empty, cannot load plans")
            // Don't show error if user is not logged in yet
            return
        }
        print("🔵 [PlansVC] Loading plans")
        viewModel.loadPlans(userId: currentUserId, forceRefresh: forceRefresh)
    }
    
    private func updateEmptyState() {
        emptyStateLabel.isHidden = !viewModel.filteredPlans.isEmpty
        tableView.isHidden = viewModel.filteredPlans.isEmpty
    }
    
    private func showError(_ message: String) {
        let alert = UIAlertController(title: "错误", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }

    // MARK: - Notification Navigation (已移到MainTabBarController全局处理)
    
    // MARK: - Plans Update Handler
    
    @objc private func handlePlansUpdated() {
        print("📢 [PlansVC] 收到 plansUpdated 通知，刷新列表...")
        loadPlans(forceRefresh: true)
    }
}

// MARK: - UITableViewDataSource

extension PlansViewController: UITableViewDataSource {
    func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        return viewModel.filteredPlans.count
    }
    
    func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        guard let cell = tableView.dequeueReusableCell(withIdentifier: "PlanCell", for: indexPath) as? PlanCell else {
            return UITableViewCell(style: .default, reuseIdentifier: nil)
        }
        cell.layoutMargins = UIEdgeInsets(top: 6, left: 16, bottom: 6, right: 16)
        let plan = viewModel.filteredPlans[indexPath.row]
        cell.configure(with: plan)
        return cell
    }
}

// MARK: - UITableViewDelegate

extension PlansViewController: UITableViewDelegate {
    func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
        let plan = viewModel.filteredPlans[indexPath.row]
        let detailVC = PlanDetailViewController(planId: plan.id)
        navigationController?.pushViewController(detailVC, animated: true)
    }
}

// MARK: - PlanCell

class PlanCell: UITableViewCell {
    
    private let statusLabel = UILabel()
    private let betAmountLabel = UILabel()
    private let dateRangeLabel = UILabel()
    private let goalLabel = UILabel()
    private let descriptionLabel = UILabel()
    
    override init(style: UITableViewCell.CellStyle, reuseIdentifier: String?) {
        super.init(style: style, reuseIdentifier: reuseIdentifier)
        setupUI()
    }
    
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    private func setupUI() {
        backgroundColor = AppTheme.Colors.background
        contentView.backgroundColor = AppTheme.Colors.secondaryBackground
        contentView.layer.cornerRadius = AppTheme.CornerRadius.planCard
        contentView.layer.borderWidth = 1
        contentView.layer.borderColor = AppTheme.Colors.separator.withAlphaComponent(0.45).cgColor
        contentView.layer.masksToBounds = true
        selectionStyle = .none

        statusLabel.font = .boldSystemFont(ofSize: 14)
        statusLabel.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(statusLabel)
        
        betAmountLabel.font = .systemFont(ofSize: 20, weight: .bold)
        betAmountLabel.textColor = AppTheme.Colors.primaryDark
        betAmountLabel.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(betAmountLabel)
        
        dateRangeLabel.font = .systemFont(ofSize: 14)
        dateRangeLabel.textColor = AppTheme.Colors.secondaryLabel
        dateRangeLabel.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(dateRangeLabel)
        
        goalLabel.font = .systemFont(ofSize: 14)
        goalLabel.textColor = AppTheme.Colors.label
        goalLabel.numberOfLines = 0
        goalLabel.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(goalLabel)

        descriptionLabel.font = AppTheme.Fonts.subheadline()
        descriptionLabel.textColor = AppTheme.Colors.secondaryLabel
        descriptionLabel.numberOfLines = 2
        descriptionLabel.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(descriptionLabel)
        
        NSLayoutConstraint.activate([
            statusLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 16),
            statusLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            
            betAmountLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 16),
            betAmountLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            
            dateRangeLabel.topAnchor.constraint(equalTo: statusLabel.bottomAnchor, constant: 8),
            dateRangeLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            dateRangeLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            
            goalLabel.topAnchor.constraint(equalTo: dateRangeLabel.bottomAnchor, constant: 8),
            goalLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            goalLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            descriptionLabel.topAnchor.constraint(equalTo: goalLabel.bottomAnchor, constant: 8),
            descriptionLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            descriptionLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            descriptionLabel.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -16)
        ])
    }
    
    func configure(with plan: BettingPlan) {
        // Status
        switch plan.status {
        case .pending:
            statusLabel.text = "待接受"
            statusLabel.textColor = AppTheme.Colors.accent
        case .pendingConfirmation:
            statusLabel.text = "待二次确认"
            statusLabel.textColor = AppTheme.Colors.primaryDark
        case .active:
            let hasEnded = plan.endDate <= Date()
            statusLabel.text = hasEnded ? "已到期" : "进行中"
            statusLabel.textColor = hasEnded ? AppTheme.Colors.tertiaryLabel : AppTheme.Colors.success
        case .completed:
            statusLabel.text = "已完成"
            statusLabel.textColor = AppTheme.Colors.tertiaryLabel
        case .cancelled:
            statusLabel.text = "已取消"
            statusLabel.textColor = AppTheme.Colors.tertiaryLabel
        case .rejected:
            statusLabel.text = "已拒绝"
            statusLabel.textColor = AppTheme.Colors.tertiaryLabel
            
        case .expired:
            statusLabel.text = "已过期"
            statusLabel.textColor = AppTheme.Colors.tertiaryLabel
        }
        
        // Bet amount
        betAmountLabel.text = "赌金: ¥\(String(format: "%.2f", plan.betAmount))"
        
        // Date range
        let dateFormatter = DateFormatter()
        dateFormatter.dateFormat = "yyyy-MM-dd"
        let startDateStr = dateFormatter.string(from: plan.startDate)
        let endDateStr = dateFormatter.string(from: plan.endDate)
        dateRangeLabel.text = "\(startDateStr) 至 \(endDateStr)"
        
        // Goal
        goalLabel.text = "目标: \(String(format: "%.1f", plan.creatorInitialWeight))kg → \(String(format: "%.1f", plan.creatorTargetWeight))kg"

        // Description
        descriptionLabel.text = plan.description ?? "无描述"
    }
}
