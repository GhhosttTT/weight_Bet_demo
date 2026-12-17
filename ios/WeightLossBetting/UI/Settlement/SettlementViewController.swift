//
//  SettlementViewController.swift
//  WeightLossBetting
//
//  Created by AI Assistant on 2026-03-25.
//

import UIKit

class SettlementViewController: UIViewController {

    // MARK: - Properties
    private let planId: String
    private let opponentName: String
    private let planTitle: String

    private var myAchievement: Bool?
    private var opponentAchievement: Bool?
    private var latestStatus: SettlementSelectionStatus?
    private var hasAppeared = false

    // MARK: - UI Elements
    private let titleLabel: UILabel = {
        let label = UILabel()
        label.text = "计划结算"
        label.font = .systemFont(ofSize: 24, weight: .bold)
        label.textAlignment = .center
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let subtitleLabel: UILabel = {
        let label = UILabel()
        label.text = "正在查询结算状态…"
        label.font = .systemFont(ofSize: 16)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.textAlignment = .center
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let mySectionLabel: UILabel = {
        let label = UILabel()
        label.text = "我的减重成果"
        label.font = .systemFont(ofSize: 18, weight: .semibold)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let myAchievementSegment: UISegmentedControl = {
        let segment = UISegmentedControl(items: ["未达成", "已达成"])
        segment.accessibilityIdentifier = "settlement.choice.self"
        segment.selectedSegmentIndex = -1
        segment.translatesAutoresizingMaskIntoConstraints = false
        return segment
    }()

    private let opponentSectionLabel: UILabel = {
        let label = UILabel()
        label.text = "对手的减重成果"
        label.font = .systemFont(ofSize: 18, weight: .semibold)
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let opponentAchievementSegment: UISegmentedControl = {
        let segment = UISegmentedControl(items: ["未达成", "已达成"])
        segment.selectedSegmentIndex = -1
        segment.translatesAutoresizingMaskIntoConstraints = false
        return segment
    }()

    private let submitButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("提交结算", for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 18, weight: .semibold)
        button.backgroundColor = AppTheme.Colors.primary
        button.setTitleColor(.white, for: .normal)
        button.layer.cornerRadius = AppTheme.CornerRadius.medium
        button.isEnabled = false
        button.translatesAutoresizingMaskIntoConstraints = false
        return button
    }()

    private let noteLabel: UILabel = {
        let label = UILabel()
        label.text = "注意：双方提交的结算结果必须一致，否则将延期结算。"
        label.font = .systemFont(ofSize: 14)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.numberOfLines = 0
        label.textAlignment = .center
        label.translatesAutoresizingMaskIntoConstraints = false
        return label
    }()

    private let disputeStatusLabel: UILabel = {
        let label = UILabel()
        label.font = .systemFont(ofSize: 14)
        label.textColor = AppTheme.Colors.secondaryLabel
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        label.isHidden = true
        return label
    }()

    private let disputeButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("反馈结算问题", for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 16, weight: .semibold)
        button.layer.cornerRadius = AppTheme.CornerRadius.medium
        button.layer.borderWidth = 1
        button.layer.borderColor = AppTheme.Colors.primary.cgColor
        button.translatesAutoresizingMaskIntoConstraints = false
        button.isHidden = true
        return button
    }()

    private let shareAchievementButton: UIButton = {
        let button = UIButton(type: .system)
        button.setTitle("查看并分享我的成果", for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 16, weight: .semibold)
        button.backgroundColor = AppTheme.Colors.primary
        button.setTitleColor(.white, for: .normal)
        button.layer.cornerRadius = AppTheme.CornerRadius.medium
        button.translatesAutoresizingMaskIntoConstraints = false
        button.isHidden = true
        return button
    }()

    // MARK: - Initialization
    init(planId: String, opponentName: String, planTitle: String) {
        self.planId = planId
        self.opponentName = opponentName
        self.planTitle = planTitle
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
        navigationItem.leftBarButtonItem = UIBarButtonItem(
            barButtonSystemItem: .close,
            target: self,
            action: #selector(closeTapped)
        )
        loadSettlementStatus()
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        if hasAppeared {
            loadSettlementStatus()
        }
        hasAppeared = true
    }

    private var submissionReceipt: String?

    @objc private func retrySettlementStatus() {
        loadSettlementStatus()
    }

    private func loadSettlementStatus() {
        submitButton.isEnabled = false
        submitButton.isHidden = true
        noteLabel.isHidden = true
        disputeStatusLabel.isHidden = true
        disputeButton.isHidden = true
        shareAchievementButton.isHidden = true
        navigationItem.rightBarButtonItem = nil
        setChoiceEnabled(false)
        SettlementService.shared.getSettlementSelectionStatus(planId: planId) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                switch result {
                case .success(let status):
                    let previousRound = self.latestStatus?.currentRound
                    if previousRound != status.currentRound {
                        self.myAchievementSegment.selectedSegmentIndex = UISegmentedControl.noSegment
                        self.opponentAchievementSegment.selectedSegmentIndex = UISegmentedControl.noSegment
                    }
                    self.navigationItem.rightBarButtonItem = UIBarButtonItem(
                        title: "刷新状态", style: .plain, target: self, action: #selector(self.retrySettlementStatus)
                    )
                    self.latestStatus = status
                    self.updateDisputeUI(status)
                    self.shareAchievementButton.isHidden = !(status.settlementCompleted && status.currentUserAchieved == true)
                    if status.inArbitration {
                        self.subtitleLabel.text = "双方多轮结果不一致，已按系统仲裁处理。"
                    } else if status.settlementCompleted {
                        self.subtitleLabel.text = "第 \(status.currentRound) 轮 · 结算已完成"
                    } else if status.matched {
                        self.subtitleLabel.text = "第 \(status.currentRound) 轮 · 双方选择已匹配，等待系统结算"
                    } else if status.creatorSubmitted && status.participantSubmitted {
                        self.subtitleLabel.text = "双方已提交，结算尚未完成。请稍后查看。"
                    } else if status.currentUserSubmitted {
                        self.subtitleLabel.text = "第 \(status.currentRound) 轮 · 已提交，等待对方确认"
                    } else {
                        self.subtitleLabel.text = status.currentRound > 1
                            ? "第 \(status.currentRound) 轮 · 请重新选择双方成果"
                            : "第 \(status.currentRound) 轮 · 请确认双方成果"
                        self.setChoiceEnabled(true)
                        self.submitButton.isHidden = false
                        self.noteLabel.isHidden = false
                        self.segmentChanged()
                    }
                case .failure:
                    self.subtitleLabel.text = self.submissionReceipt
                        ?? "暂时无法查询结算状态，请重试。"
                    self.navigationItem.rightBarButtonItem = UIBarButtonItem(
                        title: "重查状态", style: .plain, target: self, action: #selector(self.retrySettlementStatus)
                    )
                }
            }
        }
    }

    private func setChoiceEnabled(_ enabled: Bool) {
        myAchievementSegment.isEnabled = enabled
        opponentAchievementSegment.isEnabled = enabled
    }

    private func updateDisputeUI(_ status: SettlementSelectionStatus) {
        guard status.settlementCompleted, let settlementId = status.settlementId, !settlementId.isEmpty else {
            disputeStatusLabel.isHidden = true
            disputeButton.isHidden = true
            return
        }

        disputeStatusLabel.isHidden = false
        disputeButton.isHidden = false
        guard let disputeStatus = status.disputeStatus, !disputeStatus.isEmpty else {
            disputeButton.isEnabled = true
            disputeButton.setTitle("反馈结算问题", for: .normal)
            disputeStatusLabel.text = "对结算结果有疑问？可提交争议，后台审核后会更新状态。"
            return
        }

        disputeButton.isEnabled = false
        disputeButton.setTitle("争议已提交", for: .normal)
        let labels = [
            "pending": "待处理",
            "under_review": "审核中",
            "resolved": "已解决",
            "rejected": "已拒绝"
        ]
        let label = labels[disputeStatus] ?? disputeStatus
        let notes = status.disputeAdminNotes?.isEmpty == false
            ? "\n管理员备注：\(status.disputeAdminNotes!)"
            : ""
        disputeStatusLabel.text = "争议状态：\(label)\(notes)"
    }

    @objc private func disputeTapped() {
        guard let settlementId = latestStatus?.settlementId else { return }
        let alert = UIAlertController(
            title: "反馈结算问题",
            message: "请描述结算问题，至少填写10个字。",
            preferredStyle: .alert
        )
        alert.addTextField { field in
            field.placeholder = "结算问题描述（至少10个字）"
            field.autocorrectionType = .yes
        }
        alert.addAction(UIAlertAction(title: "取消", style: .cancel))
        alert.addAction(UIAlertAction(title: "提交", style: .default) { [weak self, weak alert] _ in
            guard let self = self else { return }
            let reason = alert?.textFields?.first?.text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            guard reason.count >= 10 else {
                self.showDisputeValidationError()
                return
            }
            self.disputeButton.isEnabled = false
            self.disputeButton.setTitle("提交中...", for: .disabled)
            APIService.shared.submitDispute(settlementId: settlementId, reason: reason) { [weak self] result in
                DispatchQueue.main.async {
                    guard let self = self else { return }
                    self.disputeButton.setTitle(nil, for: .disabled)
                    switch result {
                    case .success:
                        self.loadSettlementStatus()
                    case .failure(let error):
                        self.disputeButton.isEnabled = true
                        self.disputeButton.setTitle("反馈结算问题", for: .normal)
                        self.showDisputeError(error.localizedDescription)
                    }
                }
            }
        })
        present(alert, animated: true)
    }

    private func showDisputeValidationError() {
        let alert = UIAlertController(title: "描述过短", message: "请至少填写10个字。", preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }

    private func showDisputeError(_ message: String) {
        let alert = UIAlertController(title: "提交失败", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default))
        present(alert, animated: true)
    }

    // MARK: - Setup
    private func setupUI() {
        view.backgroundColor = AppTheme.Colors.background
        title = "结算"

        [myAchievementSegment, opponentAchievementSegment].forEach { segment in
            segment.selectedSegmentTintColor = AppTheme.Colors.primary
            segment.setTitleTextAttributes([.foregroundColor: AppTheme.Colors.label], for: .normal)
            segment.setTitleTextAttributes([.foregroundColor: UIColor.white], for: .selected)
        }

        view.addSubview(titleLabel)
        view.addSubview(subtitleLabel)
        view.addSubview(mySectionLabel)
        view.addSubview(myAchievementSegment)
        view.addSubview(opponentSectionLabel)
        view.addSubview(opponentAchievementSegment)
        view.addSubview(submitButton)
        view.addSubview(noteLabel)
        view.addSubview(disputeStatusLabel)
        view.addSubview(disputeButton)
        view.addSubview(shareAchievementButton)

        NSLayoutConstraint.activate([
            titleLabel.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 20),
            titleLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            titleLabel.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),

            subtitleLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 10),
            subtitleLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            subtitleLabel.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),

            mySectionLabel.topAnchor.constraint(equalTo: subtitleLabel.bottomAnchor, constant: 40),
            mySectionLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),

            myAchievementSegment.topAnchor.constraint(equalTo: mySectionLabel.bottomAnchor, constant: 10),
            myAchievementSegment.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            myAchievementSegment.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            myAchievementSegment.heightAnchor.constraint(equalToConstant: 40),

            opponentSectionLabel.topAnchor.constraint(equalTo: myAchievementSegment.bottomAnchor, constant: 30),
            opponentSectionLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),

            opponentAchievementSegment.topAnchor.constraint(equalTo: opponentSectionLabel.bottomAnchor, constant: 10),
            opponentAchievementSegment.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            opponentAchievementSegment.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            opponentAchievementSegment.heightAnchor.constraint(equalToConstant: 40),

            submitButton.topAnchor.constraint(equalTo: opponentAchievementSegment.bottomAnchor, constant: 40),
            submitButton.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            submitButton.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            submitButton.heightAnchor.constraint(equalToConstant: 56),

            noteLabel.topAnchor.constraint(equalTo: submitButton.bottomAnchor, constant: 20),
            noteLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            noteLabel.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),

            disputeStatusLabel.topAnchor.constraint(equalTo: noteLabel.bottomAnchor, constant: 16),
            disputeStatusLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            disputeStatusLabel.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),

            disputeButton.topAnchor.constraint(equalTo: disputeStatusLabel.bottomAnchor, constant: 12),
            disputeButton.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            disputeButton.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            disputeButton.heightAnchor.constraint(equalToConstant: 48),
            shareAchievementButton.topAnchor.constraint(equalTo: disputeButton.bottomAnchor, constant: 12),
            shareAchievementButton.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            shareAchievementButton.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            shareAchievementButton.heightAnchor.constraint(equalToConstant: 48),
        ])
    }

    private func setupActions() {
        myAchievementSegment.addTarget(self, action: #selector(segmentChanged), for: .valueChanged)
        opponentAchievementSegment.addTarget(self, action: #selector(segmentChanged), for: .valueChanged)
        submitButton.addTarget(self, action: #selector(submitSettlement), for: .touchUpInside)
        disputeButton.addTarget(self, action: #selector(disputeTapped), for: .touchUpInside)
        shareAchievementButton.addTarget(self, action: #selector(shareAchievementTapped), for: .touchUpInside)
    }

    // MARK: - Actions
    @objc private func segmentChanged() {
        let myIndex = myAchievementSegment.selectedSegmentIndex
        let opponentIndex = opponentAchievementSegment.selectedSegmentIndex
        myAchievement = myIndex == UISegmentedControl.noSegment ? nil : myIndex == 1
        opponentAchievement = opponentIndex == UISegmentedControl.noSegment ? nil : opponentIndex == 1

        let ready = !submitButton.isHidden && myAchievement != nil && opponentAchievement != nil
        submitButton.isEnabled = ready
        submitButton.alpha = ready ? 1 : 0.45
    }

    @objc private func shareAchievementTapped() {
        let detail = PlanDetailViewController(planId: planId)
        navigationController?.pushViewController(detail, animated: true)
    }

    @objc private func submitSettlement() {
        guard submitButton.isEnabled, !submitButton.isHidden,
              let myAchievement = myAchievement,
              let opponentAchievement = opponentAchievement else { return }

        submitButton.isEnabled = false
        setChoiceEnabled(false)
        navigationItem.rightBarButtonItem = nil
        submitButton.setTitle("提交中...", for: .disabled)

        SettlementService.shared.submitSettlementClaim(
            planId: planId,
            myAchievement: myAchievement,
            opponentAchievement: opponentAchievement
        ) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.submitButton.setTitle(nil, for: .disabled)
                switch result {
                case .success:
                    self.submissionReceipt = "选择已保存，暂时无法确认结算状态。请稍后重查，不用再提交。"
                    self.subtitleLabel.text = "选择已保存，正在查询结算状态…"
                case .failure:
                    self.submissionReceipt = "暂时无法确认选择是否已保存。请先重查状态，再决定是否重试。"
                    self.subtitleLabel.text = "正在核对选择是否已保存…"
                }
                self.loadSettlementStatus()
            }
        }
    }

    // Used only by the pending-action reminder presenter; closing never re-fetches or submits.
    var onReminderDismissed: (() -> Void)?
    var reminderPlanID: String { planId }

    @objc private func closeTapped() {
        closeScreen()
    }

    private func closeScreen() {
        if navigationController?.presentingViewController != nil {
            let onDismissed = onReminderDismissed
            dismiss(animated: true, completion: onDismissed)
        } else {
            navigationController?.popViewController(animated: true)
        }
    }
}
