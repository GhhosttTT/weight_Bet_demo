import UIKit

private extension CheckIn {
    var hasPrivatePhoto: Bool {
        userId == AuthRepository.shared.getCurrentUserId() &&
            UUID(uuidString: id) != nil && photoUrl == "/api/check-ins/\(id)/photo"
    }
}

class CheckInHistoryViewController: UIViewController {
    
    // MARK: - Properties
    
    private let viewModel = CheckInHistoryViewModel()
    private var planId: String
    private var userId: String?
    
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
    
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        title = "打卡历史"
        view.backgroundColor = AppTheme.Colors.background
        
        setupUI()
        setupBindings()
        loadCheckIns()
    }
    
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
        viewModel.onCheckInsUpdated = { [weak self] in
            self?.tableView.reloadData()
            self?.updateEmptyState()
        }
        
        viewModel.onLoadingChanged = { [weak self] isLoading in
            if isLoading {
                self?.loadingIndicator.startAnimating()
            } else {
                self?.loadingIndicator.stopAnimating()
                self?.refreshControl.endRefreshing()
            }
        }
        
        viewModel.onError = { [weak self] message in
            self?.showAlert(title: "错误", message: message)
        }
    }
    
    // MARK: - Data Loading
    
    private func loadCheckIns() {
        viewModel.loadCheckIns(planId: planId, userId: userId)
    }
    
    @objc private func refreshData() {
        viewModel.loadCheckIns(planId: planId, userId: userId, forceRefresh: true)
    }
    
    private func updateEmptyState() {
        emptyStateLabel.isHidden = !viewModel.checkIns.isEmpty
        tableView.isHidden = viewModel.checkIns.isEmpty
    }
    
    // MARK: - Helper Methods
    
    private func showAlert(title: String, message: String) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }
}

// MARK: - UITableViewDataSource

extension CheckInHistoryViewController: UITableViewDataSource {
    func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        return viewModel.checkIns.count
    }
    
    func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        let cell = tableView.dequeueReusableCell(withIdentifier: "CheckInHistoryCell", for: indexPath) as! CheckInHistoryCell
        let checkIn = viewModel.checkIns[indexPath.row]
        cell.configure(with: checkIn)
        return cell
    }
}

// MARK: - UITableViewDelegate

extension CheckInHistoryViewController: UITableViewDelegate {
    func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
        guard viewModel.checkIns.indices.contains(indexPath.row) else { return }
        let checkIn = viewModel.checkIns[indexPath.row]
        guard checkIn.hasPrivatePhoto else { return }
        navigationController?.pushViewController(
            PrivateCheckInPhotoViewController(checkInID: checkIn.id), animated: true
        )
    }
}

private final class PrivateCheckInPhotoViewController: UIViewController {
    private let checkInID: String
    private let accountID = AuthRepository.shared.getCurrentUserId()
    private var cancelRequest: (() -> Void)?
    private let photo = UIImageView()
    private let feedback = UILabel()
    private let retry = UIButton(type: .system)

    init(checkInID: String) {
        self.checkInID = checkInID
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    deinit {
        cancelRequest?()
        NotificationCenter.default.removeObserver(self)
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        title = "打卡照片"
        NotificationCenter.default.addObserver(
            self, selector: #selector(sessionEnded), name: .pendingActionsSessionDidEnd, object: nil
        )
        view.backgroundColor = AppTheme.Colors.background
        photo.contentMode = .scaleAspectFit
        photo.isAccessibilityElement = true
        photo.accessibilityLabel = "打卡照片预览"
        photo.isHidden = true
        feedback.numberOfLines = 0
        feedback.textAlignment = .center
        retry.setTitle("重新加载照片", for: .normal)
        retry.isHidden = true
        retry.addTarget(self, action: #selector(loadPhoto), for: .touchUpInside)
        let status = UIStackView(arrangedSubviews: [feedback, retry])
        status.axis = .vertical
        status.spacing = 12
        for item in [photo, status] {
            item.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(item)
        }
        NSLayoutConstraint.activate([
            photo.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 16),
            photo.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -16),
            photo.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 16),
            photo.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -16),
            status.centerYAnchor.constraint(equalTo: view.safeAreaLayoutGuide.centerYAnchor),
            status.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            status.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
        ])
        loadPhoto()
    }

    @objc private func sessionEnded() {
        DispatchQueue.main.async { [weak self] in
            self?.cancelRequest?()
            self?.cancelRequest = nil
            self?.photo.image = nil
            self?.photo.isHidden = true
            self?.feedback.text = "登录已过期，请重新登录后查看照片。"
            self?.retry.isHidden = true
        }
    }

    @objc private func loadPhoto() {
        guard let accountID, AuthRepository.shared.getCurrentUserId() == accountID else { return }
        cancelRequest?()
        feedback.text = "正在加载打卡照片…"
        retry.isHidden = true
        cancelRequest = APIService.shared.loadPrivateCheckInPhoto(id: checkInID) { [weak self] result in
            guard let self, AuthRepository.shared.getCurrentUserId() == accountID else { return }
            switch result {
            case .success(let data):
                if let image = UIImage(data: data) {
                    self.photo.image = image
                    self.photo.isHidden = false
                    self.feedback.text = nil
                } else {
                    self.feedback.text = "暂时无法读取这张照片。"
                    self.retry.isHidden = false
                }
            case .failure(let error):
                self.feedback.text = error.localizedDescription
                self.retry.isHidden = false
            }
        }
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
    
    private let photoLabel: UILabel = {
        let label = UILabel()
        label.text = "查看照片 ›"
        label.font = .preferredFont(forTextStyle: .footnote)
        label.textColor = AppTheme.Colors.primary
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
        contentView.addSubview(photoLabel)
        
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
            statusLabel.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -12),
            photoLabel.centerYAnchor.constraint(equalTo: statusLabel.centerYAnchor),
            photoLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16)
        ])
    }
    
    func configure(with checkIn: CheckIn) {
        photoLabel.isHidden = !checkIn.hasPrivatePhoto
        selectionStyle = checkIn.hasPrivatePhoto ? .default : .none
        if checkIn.hasPrivatePhoto {
            accessibilityTraits.insert(.button)
        } else {
            accessibilityTraits.remove(.button)
        }
        let dateFormatter = DateFormatter()
        // The API's check-in date is a calendar day decoded at UTC midnight.
        dateFormatter.locale = Locale(identifier: "en_US_POSIX")
        dateFormatter.calendar = Calendar(identifier: .gregorian)
        dateFormatter.timeZone = TimeZone(secondsFromGMT: 0)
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
            statusLabel.text = "已拒绝 · 不计入进度"
            statusLabel.textColor = AppTheme.Colors.error
        }
    }
}
