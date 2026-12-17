import UIKit

class CommentsViewController: UIViewController {
    
    // MARK: - UI Components
    
    private let tableView: UITableView = {
        let table = UITableView()
        table.translatesAutoresizingMaskIntoConstraints = false
        table.register(CommentCell.self, forCellReuseIdentifier: "CommentCell")
        table.estimatedRowHeight = 80
        table.rowHeight = UITableView.automaticDimension
        table.separatorStyle = .none
        table.backgroundColor = AppTheme.Colors.background
        table.contentInset = UIEdgeInsets(top: 8, left: 0, bottom: 16, right: 0)
        return table
    }()
    
    private let inputContainerView: UIView = {
        let view = UIView()
        view.backgroundColor = AppTheme.Colors.background
        view.translatesAutoresizingMaskIntoConstraints = false
        return view
    }()
    
    private let commentTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "发表评论..."
        textField.borderStyle = .roundedRect
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let sendButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("发送", for: .normal)
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()
    
    private let activityIndicator: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .large)
        indicator.translatesAutoresizingMaskIntoConstraints = false
        indicator.hidesWhenStopped = true
        return indicator
    }()
    
    // MARK: - Properties
    
    private let repository = SocialRepository()
    private var comments: [Comment] = []
    private let planId: String
    private var inputContainerBottomConstraint: NSLayoutConstraint!
    
    // MARK: - Initialization
    
    init(planId: String) {
        self.planId = planId
        super.init(nibName: nil, bundle: nil)
    }
    
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        setupUI()
        setupKeyboardObservers()
        loadComments()
    }
    
    deinit {
        NotificationCenter.default.removeObserver(self)
    }
    
    // MARK: - Setup
    
    private func setupUI() {
        title = "评论"
        view.backgroundColor = AppTheme.Colors.background
        
        view.addSubview(tableView)
        view.addSubview(inputContainerView)
        view.addSubview(activityIndicator)
        
        inputContainerView.addSubview(commentTextField)
        inputContainerView.addSubview(sendButton)

        commentTextField.backgroundColor = AppTheme.Colors.secondaryBackground
        commentTextField.layer.borderColor = AppTheme.Colors.separator.withAlphaComponent(0.7).cgColor
        commentTextField.layer.borderWidth = 1
        commentTextField.layer.cornerRadius = AppTheme.CornerRadius.medium
        commentTextField.leftView = UIView(frame: CGRect(x: 0, y: 0, width: 12, height: 1))
        commentTextField.leftViewMode = .always
        sendButton.backgroundColor = AppTheme.Colors.primary
        sendButton.setTitleColor(.white, for: .normal)
        sendButton.layer.cornerRadius = AppTheme.CornerRadius.medium
        
        tableView.delegate = self
        tableView.dataSource = self
        
        sendButton.addTarget(self, action: #selector(sendButtonTapped), for: .touchUpInside)
        commentTextField.delegate = self
        
        // Add separator line
        let separatorLine = UIView()
        separatorLine.backgroundColor = AppTheme.Colors.separator
        separatorLine.translatesAutoresizingMaskIntoConstraints = false
        inputContainerView.addSubview(separatorLine)
        
        inputContainerBottomConstraint = inputContainerView.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor)
        
        NSLayoutConstraint.activate([
            tableView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            tableView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            tableView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            tableView.bottomAnchor.constraint(equalTo: inputContainerView.topAnchor),
            
            inputContainerView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            inputContainerView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            inputContainerBottomConstraint,
            inputContainerView.heightAnchor.constraint(equalToConstant: 60),
            
            separatorLine.topAnchor.constraint(equalTo: inputContainerView.topAnchor),
            separatorLine.leadingAnchor.constraint(equalTo: inputContainerView.leadingAnchor),
            separatorLine.trailingAnchor.constraint(equalTo: inputContainerView.trailingAnchor),
            separatorLine.heightAnchor.constraint(equalToConstant: 0.5),
            
            commentTextField.leadingAnchor.constraint(equalTo: inputContainerView.leadingAnchor, constant: 16),
            commentTextField.centerYAnchor.constraint(equalTo: inputContainerView.centerYAnchor),
            commentTextField.trailingAnchor.constraint(equalTo: sendButton.leadingAnchor, constant: -8),
            
            sendButton.trailingAnchor.constraint(equalTo: inputContainerView.trailingAnchor, constant: -16),
            sendButton.centerYAnchor.constraint(equalTo: inputContainerView.centerYAnchor),
            sendButton.widthAnchor.constraint(equalToConstant: 60),
            
            activityIndicator.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            activityIndicator.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
    }
    
    private func setupKeyboardObservers() {
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(keyboardWillShow),
            name: UIResponder.keyboardWillChangeFrameNotification,
            object: nil
        )
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(keyboardWillHide),
            name: UIResponder.keyboardWillHideNotification,
            object: nil
        )
    }
    
    // MARK: - Actions
    
    private var isSendingComment = false
    private var isLoadingComments = false

    @objc private func sendButtonTapped() {
        guard !isSendingComment, !isLoadingComments else { return }
        guard let content = commentTextField.text?.trimmingCharacters(in: .whitespacesAndNewlines),
              !content.isEmpty else {
            return
        }
        
        // Validate length
        if content.count > 500 {
            showError("评论内容不能超过500个字符")
            return
        }
        
        isSendingComment = true
        sendButton.isEnabled = false
        commentTextField.isEnabled = false
        
        repository.postComment(planId: planId, content: content) { [weak self] result in
            DispatchQueue.main.async {
                self?.isSendingComment = false
                self?.sendButton.isEnabled = true
                self?.commentTextField.isEnabled = true
                
                switch result {
                case .success(let comment):
                    self?.commentTextField.text = ""
                    self?.tableView.backgroundView = nil
                    self?.comments.insert(comment, at: 0)
                    self?.tableView.insertRows(at: [IndexPath(row: 0, section: 0)], with: .automatic)
                    self?.view.endEditing(true)
                case .failure(let error):
                    if case .validationError(let message) = error as? NetworkError {
                        self?.showError(message + "\n输入内容已保留。")
                    } else {
                        self?.showError("暂时无法确认评论是否已发送。输入内容已保留，请先返回查看评论，再决定是否重发。")
                    }
                }
            }
        }
    }
    
    @objc private func keyboardWillShow(_ notification: Notification) {
        guard let keyboardFrame = notification.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect else {
            return
        }
        
        guard let window = view.window else { return }
        let frameInView = window.screen.coordinateSpace.convert(keyboardFrame, to: view)
        let safeFrame = view.safeAreaLayoutGuide.layoutFrame
        let overlap = safeFrame.intersection(frameInView)
        let coversBottomEdge = !overlap.isNull && overlap.maxY >= safeFrame.maxY
        inputContainerBottomConstraint.constant = coversBottomEdge ? -overlap.height : 0
        
        UIView.animate(withDuration: 0.3) {
            self.view.layoutIfNeeded()
        }
    }
    
    @objc private func keyboardWillHide(_ notification: Notification) {
        inputContainerBottomConstraint.constant = 0
        
        UIView.animate(withDuration: 0.3) {
            self.view.layoutIfNeeded()
        }
    }
    
    // MARK: - Data Loading
    
    @objc private func loadComments() {
        guard !isLoadingComments, !isSendingComment else { return }
        isLoadingComments = true
        sendButton.isEnabled = false
        if comments.isEmpty { showCommentState("正在加载评论…", retry: false) }
        activityIndicator.startAnimating()

        repository.getComments(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.isLoadingComments = false
                self.sendButton.isEnabled = true
                self.activityIndicator.stopAnimating()

                switch result {
                case .success(let comments):
                    self.comments = comments
                    self.tableView.reloadData()
                    if comments.isEmpty { self.showCommentState("暂无评论", retry: false) }
                    else { self.tableView.backgroundView = nil }
                case .failure:
                    if self.comments.isEmpty {
                        self.showCommentState("评论加载失败", retry: true)
                    } else {
                        self.showError("评论未能更新，仍显示上次结果。")
                    }
                }
            }
        }
    }

    private func showCommentState(_ message: String, retry: Bool) {
        let container = UIView()
        let label = UILabel()
        label.text = message
        label.textColor = .secondaryLabel
        label.textAlignment = .center
        label.numberOfLines = 0
        let stack = UIStackView(arrangedSubviews: [label])
        stack.axis = .vertical
        stack.alignment = .center
        stack.spacing = 8
        if retry {
            let button = UIButton(type: .system)
            button.setTitle("重试", for: .normal)
            button.addTarget(self, action: #selector(loadComments), for: .touchUpInside)
            stack.addArrangedSubview(button)
        }
        stack.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: container.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            stack.leadingAnchor.constraint(greaterThanOrEqualTo: container.leadingAnchor, constant: 16),
            stack.trailingAnchor.constraint(lessThanOrEqualTo: container.trailingAnchor, constant: -16),
        ])
        tableView.backgroundView = container
    }

    private func showError(_ message: String) {
        let alert = UIAlertController(title: "错误", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }
}

// MARK: - UITableViewDataSource

extension CommentsViewController: UITableViewDataSource {
    func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        return comments.count
    }
    
    func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        let cell = tableView.dequeueReusableCell(withIdentifier: "CommentCell", for: indexPath) as! CommentCell
        let comment = comments[indexPath.row]
        cell.configure(with: comment)
        return cell
    }
}

// MARK: - UITableViewDelegate

extension CommentsViewController: UITableViewDelegate {
    func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
    }
}

// MARK: - UITextFieldDelegate

extension CommentsViewController: UITextFieldDelegate {
    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        sendButtonTapped()
        return true
    }
}

// MARK: - CommentCell

class CommentCell: UITableViewCell {
    
    private let nicknameLabel: UILabel = {
        let label = UILabel()
        label.font = .boldSystemFont(ofSize: 14)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let contentLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 14)
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let timeLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 12)
        label.textColor = AppTheme.Colors.secondaryLabel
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

        contentView.addSubview(nicknameLabel)
        contentView.addSubview(contentLabel)
        contentView.addSubview(timeLabel)
        
        NSLayoutConstraint.activate([
            nicknameLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 12),
            nicknameLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 16),
            nicknameLabel.trailingAnchor.constraint(lessThanOrEqualTo: timeLabel.leadingAnchor, constant: -8),
            
            timeLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 12),
            timeLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16),
            
            contentLabel.topAnchor.constraint(equalTo: nicknameLabel.bottomAnchor, constant: 8),
            contentLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 16),
            contentLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16),
            contentLabel.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -12)
        ])
    }
    
    func configure(with comment: Comment) {
        nicknameLabel.text = comment.userNickname
        contentLabel.text = comment.content
        
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .short
        let now = Date()
        timeLabel.text = abs(comment.createdAt.timeIntervalSince(now)) < 60
            ? "刚刚" : formatter.localizedString(for: comment.createdAt, relativeTo: now)
    }
}
