import UIKit

class EditProfileViewController: UIViewController {
    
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
    
    private let nicknameTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "昵称"
        textField.borderStyle = .roundedRect
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let genderSegmentedControl: UISegmentedControl = {
        let control = UISegmentedControl(items: ["男", "女"])
        control.translatesAutoresizingMaskIntoConstraints = false
        return control
    }()
    
    private let ageTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "年龄"
        textField.borderStyle = .roundedRect
        textField.keyboardType = .numberPad
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let heightTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "身高（cm）"
        textField.borderStyle = .roundedRect
        textField.keyboardType = .decimalPad
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let currentWeightTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "当前体重（kg）"
        textField.borderStyle = .roundedRect
        textField.keyboardType = .decimalPad
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let targetWeightTextField: UITextField = {
        let textField = UITextField()
        textField.placeholder = "目标体重（kg，可选）"
        textField.borderStyle = .roundedRect
        textField.keyboardType = .decimalPad
        textField.translatesAutoresizingMaskIntoConstraints = false
        return textField
    }()
    
    private let saveButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("保存", for: .normal)
        button.backgroundColor = AppTheme.Colors.primary
        button.setTitleColor(.white, for: .normal)
        button.layer.cornerRadius = AppTheme.CornerRadius.medium
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()
    
    private let activityIndicator: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .large)
        indicator.hidesWhenStopped = true
        indicator.translatesAutoresizingMaskIntoConstraints = false
        return indicator
    }()
    
    // MARK: - Properties
    
    private let viewModel = EditProfileViewModel()
    private let user: User
    
    // MARK: - Initialization
    
    init(user: User) {
        self.user = user
        super.init(nibName: nil, bundle: nil)
    }
    
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
    
    // MARK: - Lifecycle
    
    override func viewDidLoad() {
        super.viewDidLoad()
        setupUI()
        setupActions()
        populateFields()
    }
    
    // MARK: - Setup
    
    private func setupUI() {
        title = "编辑个人信息"
        view.backgroundColor = AppTheme.Colors.background

        [nicknameTextField, ageTextField, heightTextField, currentWeightTextField,
         targetWeightTextField].forEach { field in
            field.backgroundColor = AppTheme.Colors.secondaryBackground
            field.layer.cornerRadius = AppTheme.CornerRadius.medium
            field.layer.borderWidth = 1
            field.layer.borderColor = AppTheme.Colors.separator.withAlphaComponent(0.7).cgColor
            field.leftView = UIView(frame: CGRect(x: 0, y: 0, width: 12, height: 1))
            field.leftViewMode = .always
        }
        genderSegmentedControl.selectedSegmentTintColor = AppTheme.Colors.primary
        genderSegmentedControl.setTitleTextAttributes([.foregroundColor: AppTheme.Colors.label], for: .normal)
        genderSegmentedControl.setTitleTextAttributes([.foregroundColor: UIColor.white], for: .selected)
        
        view.addSubview(scrollView)
        scrollView.addSubview(contentView)
        
        contentView.addSubview(createLabel(text: "昵称"))
        contentView.addSubview(nicknameTextField)
        contentView.addSubview(createLabel(text: "性别"))
        contentView.addSubview(genderSegmentedControl)
        contentView.addSubview(createLabel(text: "年龄"))
        contentView.addSubview(ageTextField)
        contentView.addSubview(createLabel(text: "身高"))
        contentView.addSubview(heightTextField)
        contentView.addSubview(createLabel(text: "当前体重"))
        contentView.addSubview(currentWeightTextField)
        contentView.addSubview(createLabel(text: "目标体重"))
        contentView.addSubview(targetWeightTextField)
        contentView.addSubview(saveButton)
        view.addSubview(activityIndicator)
        
        setupConstraints()
    }
    
    private func createLabel(text: String) -> UILabel {
        let label = UILabel()
        label.text = text
        label.font = .systemFont(ofSize: 14, weight: .medium)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }
    
    private func setupConstraints() {
        let labels = contentView.subviews.compactMap { $0 as? UILabel }
        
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
            
            labels[0].topAnchor.constraint(equalTo: contentView.topAnchor, constant: 24),
            labels[0].leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 32),
            
            nicknameTextField.topAnchor.constraint(equalTo: labels[0].bottomAnchor, constant: 8),
            nicknameTextField.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 32),
            nicknameTextField.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -32),
            nicknameTextField.heightAnchor.constraint(equalToConstant: 50),
            
            labels[1].topAnchor.constraint(equalTo: nicknameTextField.bottomAnchor, constant: 16),
            labels[1].leadingAnchor.constraint(equalTo: labels[0].leadingAnchor),
            
            genderSegmentedControl.topAnchor.constraint(equalTo: labels[1].bottomAnchor, constant: 8),
            genderSegmentedControl.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            genderSegmentedControl.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            
            labels[2].topAnchor.constraint(equalTo: genderSegmentedControl.bottomAnchor, constant: 16),
            labels[2].leadingAnchor.constraint(equalTo: labels[0].leadingAnchor),
            
            ageTextField.topAnchor.constraint(equalTo: labels[2].bottomAnchor, constant: 8),
            ageTextField.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            ageTextField.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            ageTextField.heightAnchor.constraint(equalToConstant: 50),
            
            labels[3].topAnchor.constraint(equalTo: ageTextField.bottomAnchor, constant: 16),
            labels[3].leadingAnchor.constraint(equalTo: labels[0].leadingAnchor),
            
            heightTextField.topAnchor.constraint(equalTo: labels[3].bottomAnchor, constant: 8),
            heightTextField.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            heightTextField.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            heightTextField.heightAnchor.constraint(equalToConstant: 50),
            
            labels[4].topAnchor.constraint(equalTo: heightTextField.bottomAnchor, constant: 16),
            labels[4].leadingAnchor.constraint(equalTo: labels[0].leadingAnchor),
            
            currentWeightTextField.topAnchor.constraint(equalTo: labels[4].bottomAnchor, constant: 8),
            currentWeightTextField.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            currentWeightTextField.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            currentWeightTextField.heightAnchor.constraint(equalToConstant: 50),
            
            labels[5].topAnchor.constraint(equalTo: currentWeightTextField.bottomAnchor, constant: 16),
            labels[5].leadingAnchor.constraint(equalTo: labels[0].leadingAnchor),
            
            targetWeightTextField.topAnchor.constraint(equalTo: labels[5].bottomAnchor, constant: 8),
            targetWeightTextField.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            targetWeightTextField.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            targetWeightTextField.heightAnchor.constraint(equalToConstant: 50),
            
            saveButton.topAnchor.constraint(equalTo: targetWeightTextField.bottomAnchor, constant: 32),
            saveButton.leadingAnchor.constraint(equalTo: nicknameTextField.leadingAnchor),
            saveButton.trailingAnchor.constraint(equalTo: nicknameTextField.trailingAnchor),
            saveButton.heightAnchor.constraint(equalToConstant: 56),
            saveButton.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -32),
            
            activityIndicator.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            activityIndicator.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
    }
    
    private func setupActions() {
        saveButton.addTarget(self, action: #selector(saveButtonTapped), for: .touchUpInside)
        
        // Add tap gesture to dismiss keyboard
        let tapGesture = UITapGestureRecognizer(target: self, action: #selector(dismissKeyboard))
        view.addGestureRecognizer(tapGesture)
    }
    
    private func populateFields() {
        nicknameTextField.text = user.nickname
        
        switch user.gender {
        case .male:
            genderSegmentedControl.selectedSegmentIndex = 0
        case .female:
            genderSegmentedControl.selectedSegmentIndex = 1
        }
        
        ageTextField.text = "\(user.age)"
        heightTextField.text = String(format: "%.1f", user.height)
        currentWeightTextField.text = String(format: "%.1f", user.currentWeight)
        
        if let targetWeight = user.targetWeight {
            targetWeightTextField.text = String(format: "%.1f", targetWeight)
        }
    }
    
    // MARK: - Actions
    
    @objc private func saveButtonTapped() {
        guard let nickname = nicknameTextField.text, !nickname.isEmpty else {
            showAlert(message: "请输入昵称。")
            return
        }
        guard let age = Int(ageTextField.text ?? "") else {
            showAlert(message: "年龄请输入 13–120 岁之间的整数。")
            return
        }
        guard let height = Double(heightTextField.text ?? "") else {
            showAlert(message: "身高请输入 100–250 cm 之间的数字。")
            return
        }
        guard let weight = Double(currentWeightTextField.text ?? "") else {
            showAlert(message: "当前体重请输入 30–300 kg 之间的数字。")
            return
        }

        let targetText = targetWeightTextField.text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let targetWeight = Double(targetText)
        guard targetText.isEmpty || targetWeight != nil else {
            showAlert(message: "目标体重请输入 30–300 kg 之间的数字，或留空。")
            return
        }

        let gender: Gender
        switch genderSegmentedControl.selectedSegmentIndex {
        case 0:
            gender = .male
        case 1:
            gender = .female
        default:
            gender = .male  // Default to male if index is out of range
        }
        
        activityIndicator.startAnimating()
        saveButton.isEnabled = false
        
        viewModel.updateProfile(
            userId: user.id,
            nickname: nickname,
            gender: gender,
            age: age,
            height: height,
            currentWeight: weight,
            targetWeight: targetWeight
        ) { [weak self] result in
            DispatchQueue.main.async {
                self?.activityIndicator.stopAnimating()
                self?.saveButton.isEnabled = true
                
                switch result {
                case .success:
                    self?.navigationController?.popViewController(animated: true)
                    
                case .failure(let error):
                    self?.showAlert(message: error.localizedDescription)
                }
            }
        }
    }
    
    @objc private func dismissKeyboard() {
        view.endEditing(true)
    }
    
    // MARK: - Helper
    
    private func showAlert(message: String) {
        let alert = UIAlertController(title: "错误", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }
}
