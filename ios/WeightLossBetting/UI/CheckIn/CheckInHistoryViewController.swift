import UIKit

class CheckInHistoryViewController: UIViewController {
    
    // MARK: - Properties
    
    private let viewModel = CheckInHistoryViewModel()
    private var planId: String?
    private var userId: String?
    private var localOnly = false
    
    // MARK: - UI Components
    
    private let tableView: UITableView = {
        let tableView = UITableView()
        tableView.translatesAutoresizingMaskIntoConstraints = false
        tableView.rowHeight = UITableView.automaticDimension
        tableView.estimatedRowHeight = 100
        return tableView
    }()
    
    private let refreshControl = UIRefreshControl()
    
    private let loadingIndicator: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .large)
        indicator.hidesWhenStopped = true
        indicator.translatesAutoresizingMaskIntoConstraints = false
        return indicator
    }()
    
    private let emptyStateLabel: UILabel = {
        let label = UILabel()
        label.text = "还没有打卡记录\n完成一次打卡后会显示在这里"
        label.textAlignment = .center
        label.textColor = AppTheme.Colors.secondaryLabel
        label.font = AppTheme.Fonts.callout()
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        label.isHidden = true
        return label
    }()
    
    // MARK: - Initialization
    
    init(planId: String, userId: String? = nil) {
        self.planId = planId
        self.userId = userId
        super.init(nibName: nil, bundle: nil)
    }
    
    init(localOnly: Bool) {
        self.localOnly = localOnly
        self.planId = nil
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        title = localOnly ? "本机记录" : "打卡历史"
        view.backgroundColor = AppTheme.Colors.background
        
        setupUI()
        setupBindings()
        NotificationCenter.default.addObserver(self, selector: #selector(refreshLocalHistory),
            name: OfflineSyncManager.historyChanged, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(refreshLocalHistory),
            name: AuthRepository.identityChanged, object: nil)
        viewModel.open(planId: planId, userId: userId, localOnly: localOnly)
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        viewModel.refreshLocal()
    }

    @objc private func refreshLocalHistory() { viewModel.refreshLocal() }
    
    // MARK: - Setup
    
    private func setupUI() {
        view.addSubview(tableView)
        view.addSubview(loadingIndicator)
        view.addSubview(emptyStateLabel)

        tableView.backgroundColor = AppTheme.Colors.background
        tableView.separatorStyle = .none
        tableView.contentInset = UIEdgeInsets(top: 8, left: 0, bottom: 16, right: 0)
        
        NSLayoutConstraint.activate([
            tableView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            tableView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            tableView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            tableView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            
            loadingIndicator.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            loadingIndicator.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            
            emptyStateLabel.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            emptyStateLabel.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
        
        tableView.register(CheckInHistoryCell.self, forCellReuseIdentifier: "CheckInHistoryCell")
        tableView.dataSource = self
        tableView.delegate = self
        
        refreshControl.addTarget(self, action: #selector(refreshData), for: .valueChanged)
        tableView.refreshControl = refreshControl
    }
    
    private func setupBindings() {
        viewModel.onChanged = { [weak self] in self?.render() }
    }

    @objc private func refreshData() {
        if localOnly { viewModel.refreshLocal(); refreshControl.endRefreshing() }
        else { viewModel.reload() }
    }

    private var shownIdentity: Bool {
        return viewModel.identity.map { AuthRepository.shared.isCurrent($0) } == true
    }

    private func render() {
        tableView.reloadData()
        let valid = shownIdentity
        let hasRows = valid && (!viewModel.localRows.isEmpty || !viewModel.checkIns.isEmpty)
        let loading = valid && viewModel.loading
        if loading && !hasRows { loadingIndicator.startAnimating() } else { loadingIndicator.stopAnimating() }
        if !loading { refreshControl.endRefreshing() }
        tableView.isHidden = !hasRows && !loading && viewModel.error == nil
        emptyStateLabel.isHidden = hasRows || loading
        if !valid { emptyStateLabel.text = "请先登录" }
        else if let error = viewModel.error, !hasRows { emptyStateLabel.text = "服务器历史暂不可用\n" + error }
        else { emptyStateLabel.text = localOnly ? "暂无本机记录" : "还没有打卡记录" }
        // Local records remain visible independently of a failed server GET.
        if valid, let error = viewModel.error, hasRows {
            let label = UILabel(frame: CGRect(x: 0, y: 0, width: tableView.bounds.width, height: 56))
            label.numberOfLines = 0; label.textAlignment = .center
            label.font = AppTheme.Fonts.callout(); label.textColor = AppTheme.Colors.secondaryLabel
            label.text = "服务器历史暂不可用 · 下拉重新加载\n" + error
            tableView.tableFooterView = label
        } else { tableView.tableFooterView = nil }
    }
}

extension CheckInHistoryViewController: UITableViewDataSource {
    func numberOfSections(in tableView: UITableView) -> Int { 2 }

    func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        guard shownIdentity else { return 0 }
        return section == 0 ? viewModel.localRows.count : viewModel.checkIns.count
    }

    func tableView(_ tableView: UITableView, titleForHeaderInSection section: Int) -> String? {
        guard shownIdentity else { return nil }
        if section == 0 { return viewModel.localRows.isEmpty ? nil : "本机记录（不计入服务器打卡历史）" }
        return viewModel.checkIns.isEmpty ? nil : "服务器打卡历史"
    }

    func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        guard shownIdentity else { return UITableViewCell() }
        if indexPath.section == 0 {
            guard viewModel.localRows.indices.contains(indexPath.row) else { return UITableViewCell() }
            let row = viewModel.localRows[indexPath.row]
            let cell = UITableViewCell(style: .subtitle, reuseIdentifier: nil)
            let formatter = DateFormatter()
            formatter.dateFormat = "yyyy-MM-dd HH:mm ZZZZZ"
            let day = row.day.map { "打卡日 \($0)\n" } ?? ""
            cell.textLabel?.text = row.status
            cell.textLabel?.numberOfLines = 0
            cell.detailTextLabel?.numberOfLines = 0
            cell.detailTextLabel?.text = "\(day)记录时刻 \(formatter.string(from: row.recordedAt))（非归属日）\n计划 \(row.planId) · \(String(format: "%.1f kg", row.weight))"
            cell.selectionStyle = .none
            return cell
        }
        guard viewModel.checkIns.indices.contains(indexPath.row) else { return UITableViewCell() }
        let cell = tableView.dequeueReusableCell(withIdentifier: "CheckInHistoryCell", for: indexPath) as! CheckInHistoryCell
        cell.configure(with: viewModel.checkIns[indexPath.row])
        return cell
    }
}

// MARK: - UITableViewDelegate

extension CheckInHistoryViewController: UITableViewDelegate {
    func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
    }
}

// MARK: - CheckInHistoryCell

class CheckInHistoryCell: UITableViewCell {
    
    private let dateLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 16, weight: .semibold)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let weightLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 24, weight: .bold)
        label.textColor = AppTheme.Colors.primary
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let noteLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 14)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.numberOfLines = 2
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let statusLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 12)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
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

        contentView.addSubview(dateLabel)
        contentView.addSubview(weightLabel)
        contentView.addSubview(noteLabel)
        contentView.addSubview(statusLabel)
        
        NSLayoutConstraint.activate([
            dateLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 12),
            dateLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 16),
            
            weightLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 12),
            weightLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16),
            
            noteLabel.topAnchor.constraint(equalTo: dateLabel.bottomAnchor, constant: 8),
            noteLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 16),
            noteLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16),
            
            statusLabel.topAnchor.constraint(equalTo: noteLabel.bottomAnchor, constant: 8),
            statusLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 16),
            statusLabel.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -12)
        ])
    }
    
    func configure(with checkIn: CheckIn) {
        let dateFormatter = DateFormatter()
        dateFormatter.dateFormat = "yyyy-MM-dd"
        dateLabel.text = dateFormatter.string(from: checkIn.checkInDate)
        
        weightLabel.text = String(format: "%.1f kg", checkIn.weight)
        
        if let note = checkIn.note, !note.isEmpty {
            noteLabel.text = note
            noteLabel.isHidden = false
        } else {
            noteLabel.isHidden = true
        }
        
        switch checkIn.reviewStatus {
        case .pending:
            statusLabel.text = "待审核"
            statusLabel.textColor = AppTheme.Colors.accent
        case .approved:
            statusLabel.text = "已通过"
            statusLabel.textColor = AppTheme.Colors.success
        case .rejected:
            statusLabel.text = "已拒绝"
            statusLabel.textColor = AppTheme.Colors.error
        }
    }
}
