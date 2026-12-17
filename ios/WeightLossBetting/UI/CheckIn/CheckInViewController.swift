import UIKit

class CheckInViewController: UIViewController {
    
    // MARK: - Properties
    
    private let viewModel = CheckInViewModel()
    private let plan: BettingPlan
    private var photoPreviewHeight: NSLayoutConstraint?
    private var photoPreviewSpacing: NSLayoutConstraint?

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
    
    private let titleLabel: UILabel = {
        let label = UILabel()
        label.text = "记录今日体重"
        label.font = AppTheme.Fonts.title1()
        label.textColor = AppTheme.Colors.label
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let weightTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "当前体重 (kg)"
        textField.accessibilityLabel = "当前体重，公斤"
        textField.keyboardType = .decimalPad
        textField.borderStyle = .roundedRect
        textField.backgroundColor = AppTheme.Colors.secondaryBackground
        textField.layer.borderColor = AppTheme.Colors.separator.withAlphaComponent(0.7).cgColor
        textField.layer.borderWidth = 1
        textField.layer.cornerRadius = AppTheme.CornerRadius.medium
        textField.clipsToBounds = true
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let contextLabel: UILabel = {
        let label = UILabel()
        label.font = .preferredFont(forTextStyle: .subheadline)
        label.adjustsFontForContentSizeCategory = true
        label.textColor = AppTheme.Colors.secondaryLabel
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let photoImageView: UIImageView = {
        let imageView = UIImageView()
        imageView.isHidden = true
        imageView.contentMode = .scaleAspectFill
        imageView.clipsToBounds = true
        imageView.backgroundColor = AppTheme.Colors.tertiaryBackground
        imageView.layer.cornerRadius = 8
        imageView.translatesAutoresizingMaskIntoConstraints = false
        return imageView
    }()
    
    private let selectPhotoButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("添加体重秤照片（可选）", for: .normal)
        button.setTitleColor(AppTheme.Colors.primary, for: .normal)
        button.backgroundColor = AppTheme.Colors.secondaryBackground
        button.layer.borderColor = AppTheme.Colors.primary.cgColor
        button.layer.borderWidth = 1
        button.layer.cornerRadius = AppTheme.CornerRadius.medium
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()
    
    private let photoProgressView: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .medium)
        indicator.hidesWhenStopped = true
        indicator.translatesAutoresizingMaskIntoConstraints = false
        return indicator
    }()
    
    private let noteTextView: UITextView = {
        let textView = UITextView()
        textView.font = .systemFont(ofSize: 16)
        textView.accessibilityLabel = "备注（可选）"
        textView.layer.borderColor = AppTheme.Colors.separator.cgColor
        textView.layer.borderWidth = 1
        textView.backgroundColor = AppTheme.Colors.secondaryBackground
        textView.layer.cornerRadius = AppTheme.CornerRadius.medium
        textView.translatesAutoresizingMaskIntoConstraints = false
        return textView
    }()
    
    private let notePlaceholderLabel: UILabel = {
        let label = UILabel()
        label.text = "备注 (可选)"
        label.font = .systemFont(ofSize: 16)
        label.textColor = .placeholderText
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()
    
    private let submitButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("提交打卡", for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 16, weight: .semibold)
        button.backgroundColor = AppTheme.Colors.accent
        button.setTitleColor(.white, for: .normal)
        button.layer.cornerRadius = AppTheme.CornerRadius.large
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()
    
    private let loadingIndicator: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .large)
        indicator.hidesWhenStopped = true
        indicator.translatesAutoresizingMaskIntoConstraints = false
        return indicator
    }()
    
    // MARK: - Initialization
    
    init(plan: BettingPlan) {
        self.plan = plan
        super.init(nibName: nil, bundle: nil)
    }
    
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        title = "每日打卡"
        view.backgroundColor = AppTheme.Colors.background
        
        setupUI()
        setupBindings()
        setupKeyboardHandling()
        updateContext()
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        updateContext()
    }

    private func updateContext() {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "zh_CN")
        formatter.dateFormat = "yyyy年M月d日"
        contextLabel.text = "\(plan.checkInDisplayName) · \(formatter.string(from: Date()))"
    }

    // MARK: - Setup
    
    private func setupUI() {
        view.addSubview(scrollView)
        scrollView.addSubview(contentView)
        
        contentView.addSubview(titleLabel)
        contentView.addSubview(weightTextField)
        contentView.addSubview(contextLabel)
        contentView.addSubview(photoImageView)
        contentView.addSubview(selectPhotoButton)
        contentView.addSubview(photoProgressView)
        contentView.addSubview(noteTextView)
        contentView.addSubview(notePlaceholderLabel)
        contentView.addSubview(submitButton)
        contentView.addSubview(loadingIndicator)
        
        let previewHeight = photoImageView.heightAnchor.constraint(equalToConstant: 0)
        let previewSpacing = photoImageView.topAnchor.constraint(equalTo: selectPhotoButton.bottomAnchor)
        photoPreviewHeight = previewHeight
        photoPreviewSpacing = previewSpacing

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
            
            titleLabel.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 24),
            titleLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 24),
            titleLabel.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -24),
            
            contextLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 8),
            contextLabel.leadingAnchor.constraint(equalTo: titleLabel.leadingAnchor),
            contextLabel.trailingAnchor.constraint(equalTo: titleLabel.trailingAnchor),

            weightTextField.topAnchor.constraint(equalTo: contextLabel.bottomAnchor, constant: 20),
            weightTextField.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 24),
            weightTextField.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -24),
            weightTextField.heightAnchor.constraint(equalToConstant: 44),
            
            selectPhotoButton.topAnchor.constraint(equalTo: weightTextField.bottomAnchor, constant: 16),
            selectPhotoButton.leadingAnchor.constraint(equalTo: weightTextField.leadingAnchor),
            selectPhotoButton.trailingAnchor.constraint(equalTo: weightTextField.trailingAnchor),
            selectPhotoButton.heightAnchor.constraint(greaterThanOrEqualToConstant: 44),

            previewSpacing,
            photoImageView.centerXAnchor.constraint(equalTo: contentView.centerXAnchor),
            photoImageView.widthAnchor.constraint(equalToConstant: 160),
            previewHeight,

            photoProgressView.trailingAnchor.constraint(equalTo: selectPhotoButton.trailingAnchor, constant: -8),
            photoProgressView.centerYAnchor.constraint(equalTo: selectPhotoButton.centerYAnchor),

            noteTextView.topAnchor.constraint(equalTo: photoImageView.bottomAnchor, constant: 16),
            noteTextView.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 24),
            noteTextView.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -24),
            noteTextView.heightAnchor.constraint(equalToConstant: 100),
            
            notePlaceholderLabel.topAnchor.constraint(equalTo: noteTextView.topAnchor, constant: 8),
            notePlaceholderLabel.leadingAnchor.constraint(equalTo: noteTextView.leadingAnchor, constant: 5),
            
            submitButton.topAnchor.constraint(equalTo: noteTextView.bottomAnchor, constant: 32),
            submitButton.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 24),
            submitButton.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -24),
            submitButton.heightAnchor.constraint(equalToConstant: 60),
            
            loadingIndicator.topAnchor.constraint(equalTo: submitButton.bottomAnchor, constant: 16),
            loadingIndicator.centerXAnchor.constraint(equalTo: contentView.centerXAnchor),
            loadingIndicator.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -24)
        ])
        
        selectPhotoButton.addTarget(self, action: #selector(selectPhotoTapped), for: .touchUpInside)
        submitButton.addTarget(self, action: #selector(submitTapped), for: .touchUpInside)
        
        noteTextView.delegate = self
        
        let tapGesture = UITapGestureRecognizer(target: self, action: #selector(dismissKeyboard))
        tapGesture.cancelsTouchesInView = false
        view.addGestureRecognizer(tapGesture)
    }
    
    private var retryPhotoOnly = false
    private var historyCheckOnly = false
    private var canOnlyReturnToPlan = false

    private func setupBindings() {
        viewModel.onPhotoUploadStateChanged = { [weak self] state in
            switch state {
            case .idle:
                self?.photoProgressView.stopAnimating()
                
            case .loading:
                self?.photoProgressView.startAnimating()
                
            case .success(let photoUrl):
                self?.photoProgressView.stopAnimating()
                if photoUrl != "pending" {
                    self?.showAlert(title: "照片已上传", message: "照片已添加到打卡记录。")
                }
                
            case .error(let message):
                self?.photoProgressView.stopAnimating()
                self?.showAlert(title: "错误", message: message)
            }
        }
        
        viewModel.onCheckInStateChanged = { [weak self] state in
            switch state {
            case .idle:
                self?.loadingIndicator.stopAnimating()
                self?.submitButton.isEnabled = true
                
            case .loading:
                self?.loadingIndicator.startAnimating()
                self?.submitButton.isEnabled = false
                
            case .success(let record):
                self?.retryPhotoOnly = false
                self?.loadingIndicator.stopAnimating()
                self?.submitButton.isEnabled = false
                let offline = record.id.hasPrefix("offline-")
                let title = offline ? "已存本机，待同步" : "打卡已保存"
                let pendingSync = self?.photoImageView.image == nil ? "联网后会同步体重记录。" : "联网后会同步体重记录；照片尚未上传。"
                let message = offline ? pendingSync :
                    (record.reviewStatus == .pending ? "记录待审核，通过后会计入进度。" : "可在打卡历史查看这条记录。")
                self?.showAlert(title: title, message: message) {
                    self?.navigationController?.popViewController(animated: true)
                }

            case .savedWithPhotoError(let message):
                self?.retryPhotoOnly = true
                self?.loadingIndicator.stopAnimating()
                self?.submitButton.setTitle("重试上传照片", for: .normal)
                self?.submitButton.isEnabled = true
                self?.weightTextField.isEnabled = false
                self?.noteTextView.isEditable = false
                self?.showAlert(title: "打卡已保存，照片未上传", message: message + "\n无需重新打卡。")

            case .needsHistoryCheck(let message):
                guard let self else { return }
                self.historyCheckOnly = true
                self.loadingIndicator.stopAnimating()
                self.submitButton.setTitle("核对打卡记录", for: .normal)
                self.submitButton.isEnabled = true
                self.weightTextField.isEnabled = false
                self.noteTextView.isEditable = false
                self.selectPhotoButton.isEnabled = false
                self.showAlert(title: "暂未确认保存结果", message: message)

            case .planEnded:
                self?.showEndedPlan()

            case .existingRecord(let hasUnsubmittedPhoto):
                guard let self else { return }
                self.loadingIndicator.stopAnimating()
                self.submitButton.isEnabled = false
                self.weightTextField.isEnabled = false
                self.noteTextView.isEditable = false
                self.selectPhotoButton.isEnabled = false
                let baseMessage = "同一计划每天只保留一条打卡，本次提交不会覆盖原记录。请在打卡历史查看审核状态。"
                let message = hasUnsubmittedPhoto ? baseMessage + "\n本次选中的照片未上传。" : baseMessage
                let alert = UIAlertController(title: "当天已有打卡", message: message, preferredStyle: .alert)
                alert.addAction(UIAlertAction(title: "查看打卡历史", style: .default) { [weak self] _ in
                    guard let self else { return }
                    self.navigationController?.pushViewController(CheckInHistoryViewController(planId: self.plan.id), animated: true)
                })
                alert.addAction(UIAlertAction(title: "完成", style: .cancel) { [weak self] _ in
                    self?.navigationController?.popViewController(animated: true)
                })
                self.present(alert, animated: true)

            case .error(let message):
                self?.loadingIndicator.stopAnimating()
                self?.submitButton.isEnabled = true
                self?.showAlert(title: "错误", message: message)
            }
        }
    }
    
    private func setupKeyboardHandling() {
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(keyboardWillShow),
            name: UIResponder.keyboardWillShowNotification,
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
    
    @objc private func selectPhotoTapped() {
        let alert = UIAlertController(title: "选择照片来源", message: nil, preferredStyle: .actionSheet)
        
        alert.addAction(UIAlertAction(title: "拍照", style: .default) { [weak self] _ in
            self?.openCamera()
        })
        
        alert.addAction(UIAlertAction(title: "从相册选择", style: .default) { [weak self] _ in
            self?.openPhotoLibrary()
        })
        
        alert.addAction(UIAlertAction(title: "取消", style: .cancel))
        
        if let popover = alert.popoverPresentationController {
            popover.sourceView = selectPhotoButton
            popover.sourceRect = selectPhotoButton.bounds
        }
        present(alert, animated: true)
    }

    @objc private func submitTapped() {
        view.endEditing(true)
        if canOnlyReturnToPlan {
            returnToAffectedPlan()
            return
        }
        if historyCheckOnly {
            viewModel.recheckSubmittedHistory()
            return
        }
        if retryPhotoOnly {
            viewModel.retrySavedPhoto()
            return
        }
        guard plan.endDate > Date() else {
            showEndedPlan()
            return
        }
        guard let weightText = weightTextField.text, !weightText.isEmpty else {
            showAlert(title: "错误", message: "请输入体重")
            return
        }
        
        guard let weight = Double(weightText) else {
            showAlert(title: "错误", message: "请输入有效的体重数值")
            return
        }
        
        let note = noteTextView.text.isEmpty ? nil : noteTextView.text
        
        updateContext()
        viewModel.createCheckIn(planId: plan.id, weight: weight, note: note)
    }

    private func showEndedPlan() {
        guard !canOnlyReturnToPlan else { return }
        view.endEditing(true)
        canOnlyReturnToPlan = true
        loadingIndicator.stopAnimating()
        weightTextField.isEnabled = false
        noteTextView.isEditable = false
        selectPhotoButton.isEnabled = false
        submitButton.setTitle("返回计划", for: .normal)
        submitButton.isEnabled = true
        let alert = UIAlertController(
            title: "计划已到期",
            message: "这次没有新增打卡。你可以返回计划查看结算状态。",
            preferredStyle: .alert
        )
        alert.addAction(UIAlertAction(title: "留在此页", style: .cancel))
        alert.addAction(UIAlertAction(title: "返回计划", style: .default) { [weak self] _ in
            self?.returnToAffectedPlan()
        })
        present(alert, animated: true)
    }

    private func returnToAffectedPlan() {
        guard let navigationController else { dismiss(animated: true); return }
        if let previous = navigationController.viewControllers.dropLast().last as? PlanDetailViewController,
           previous.planId == plan.id {
            navigationController.popViewController(animated: true)
        } else {
            let detail = PlanDetailViewController(planId: plan.id)
            navigationController.setViewControllers(
                Array(navigationController.viewControllers.dropLast()) + [detail], animated: true
            )
        }
    }

    @objc private func dismissKeyboard() {
        view.endEditing(true)
    }
    
    @objc private func keyboardWillShow(notification: NSNotification) {
        guard let keyboardFrame = notification.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect else {
            return
        }
        
        let contentInsets = UIEdgeInsets(top: 0, left: 0, bottom: keyboardFrame.height, right: 0)
        scrollView.contentInset = contentInsets
        scrollView.scrollIndicatorInsets = contentInsets
    }
    
    @objc private func keyboardWillHide(notification: NSNotification) {
        scrollView.contentInset = .zero
        scrollView.scrollIndicatorInsets = .zero
    }
    
    // MARK: - Helper Methods
    
    private func showAlert(title: String, message: String, completion: (() -> Void)? = nil) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default) { _ in
            completion?()
        })
        present(alert, animated: true)
    }
}

// MARK: - UITextViewDelegate

extension CheckInViewController: UITextViewDelegate {
    func textViewDidChange(_ textView: UITextView) {
        notePlaceholderLabel.isHidden = !textView.text.isEmpty
    }
}

// MARK: - UIImagePickerControllerDelegate

extension CheckInViewController: UIImagePickerControllerDelegate, UINavigationControllerDelegate {
    private func openCamera() {
        guard UIImagePickerController.isSourceTypeAvailable(.camera) else {
            showAlert(title: "错误", message: "相机不可用")
            return
        }
        
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = self
        picker.allowsEditing = true
        present(picker, animated: true)
    }
    
    private func openPhotoLibrary() {
        let picker = UIImagePickerController()
        picker.sourceType = .photoLibrary
        picker.delegate = self
        picker.allowsEditing = true
        present(picker, animated: true)
    }
    
    func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey : Any]) {
        picker.dismiss(animated: true)
        
        guard let image = info[.editedImage] as? UIImage ?? info[.originalImage] as? UIImage else {
            return
        }
        
        guard let imageData = compressImage(image) else {
            showAlert(title: "无法添加照片", message: "请换一张照片，或不添加照片直接打卡。")
            return
        }
        photoImageView.image = image
        photoImageView.isHidden = false
        photoPreviewHeight?.constant = 144
        photoPreviewSpacing?.constant = 12
        selectPhotoButton.setTitle("更换体重秤照片", for: .normal)
        viewModel.uploadPhoto(imageData: imageData)
    }
    
    func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
        picker.dismiss(animated: true)
    }
    
    private func compressImage(_ image: UIImage) -> Data? {
        let maxSize: CGFloat = 1024
        var compression: CGFloat = 0.8
        
        // Resize image
        let size = image.size
        let scale = min(maxSize / size.width, maxSize / size.height)
        
        let newSize = CGSize(width: size.width * scale, height: size.height * scale)
        
        UIGraphicsBeginImageContextWithOptions(newSize, false, 1.0)
        image.draw(in: CGRect(origin: .zero, size: newSize))
        let resizedImage = UIGraphicsGetImageFromCurrentImageContext()
        UIGraphicsEndImageContext()
        
        // Compress to JPEG
        return resizedImage?.jpegData(compressionQuality: compression)
    }
}
