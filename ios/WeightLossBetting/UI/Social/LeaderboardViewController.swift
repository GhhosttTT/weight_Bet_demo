import UIKit

/// Kept for existing integrations only. Do not fetch rankings without an explicit
/// participation scope: a legacy server may still return unrestricted ranking rows.
final class LeaderboardViewController: UIViewController {
    override func viewDidLoad() {
        super.viewDidLoad()
        title = "排行榜"
        view.backgroundColor = AppTheme.Colors.background

        let label = UILabel()
        label.text = "榜单暂未开放"
        label.textAlignment = .center
        label.textColor = AppTheme.Colors.secondaryLabel
        label.font = .preferredFont(forTextStyle: .body)
        label.adjustsFontForContentSizeCategory = true
        label.numberOfLines = 0
        label.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(label)
        NSLayoutConstraint.activate([
            label.leadingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.leadingAnchor, constant: 24),
            label.trailingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.trailingAnchor, constant: -24),
            label.centerYAnchor.constraint(equalTo: view.safeAreaLayoutGuide.centerYAnchor)
        ])
    }
}
