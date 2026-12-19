# Weight Loss Betting iOS App

iOS 客户端采用 Swift + MVVM + Alamofire + Core Data 架构开发。

### Google 登录配置

Google 登录使用 `GoogleSignIn` Pod。请在 Xcode 的 App Target Build Settings 配置
`GOOGLE_CLIENT_ID`，并配置 `GOOGLE_REVERSED_CLIENT_ID` 的 URL Scheme；项目会把前者写入
`GIDClientID` 并在启动时初始化 GoogleSignIn。登录完成后客户端会把 ID Token 交给后端
`/api/auth/google`，由后端完成身份校验。未配置时，两端都会禁用 Google 登录按钮并显示统一提示。

充值使用 Stripe PaymentSheet。请执行 `pod install` 更新依赖，客户端请求 `/api/payments/charge/intent`
获取 client secret，PaymentSheet 完成确认后由 Stripe Webhook 更新余额；提现使用 Stripe Connect Express，
绑定支付方式使用 `/api/payments/setup-intent` 和 PaymentSheet，iOS 页面不读取或保存完整卡号、有效期和安全码；
用户需要先完成提现账户认证。
提现页面提供“设置账户”入口，会打开 Stripe Connect Express 认证页面。

在 Xcode 的 Build Settings 增加 `STRIPE_PUBLISHABLE_KEY`，或在构建配置中注入同名变量；
AppDelegate 会用它初始化 Stripe SDK。真实环境同时配置后端 `PAYMENT_PROVIDER=stripe`、
`STRIPE_SECRET_KEY` 和 `STRIPE_WEBHOOK_SECRET`。
同时在 Xcode 的 Build Settings 配置 `API_BASE_URL`，生产环境必须使用 HTTPS 地址。
成果分享链接由后端 `PUBLIC_API_URL` 返回，客户端不会拼接占位域名；生产环境请同时配置后端
`PUBLIC_API_URL` 和 `PUBLIC_APP_URL`，并将 `API_BASE_URL` 指向同一套正式服务。
`GOOGLE_REVERSED_CLIENT_ID` 会写入登录完成后的回调 URL Scheme。两个 Google 构建变量都替换默认占位符后，登录按钮才会启用。

成果页注册归因使用 Universal Links。工程已声明 `applinks:weightbet.app`，正式发布前需要将
entitlements 和后端 `/.well-known/apple-app-site-association` 的域名、Apple Team ID 配置为正式值；
后端的 `IOS_APPLE_TEAM_ID` 与 `IOS_BUNDLE_ID` 必须和签名构建完全一致。
从成果页进入后使用 Google 登录时，系统暂存的 `ref` 会随请求提交；只有首次创建的 Google 用户会计入注册归因，登录完成后本地来源值会清除。
未安装 App 或 Universal Link 未唤起时，`PUBLIC_APP_URL/register?ref=...` 应由反向代理转发到后端 Web 注册回退页。

## 项目结构

```
ios/
├── Podfile                          # CocoaPods 依赖配置
├── WeightLossBetting/
│   ├── AppDelegate.swift            # 应用入口,配置 Google Sign-In、Stripe 和 APNs
│   ├── SceneDelegate.swift          # 场景管理,处理登录状态
│   ├── Info.plist                   # 应用配置文件
│   │
│   ├── Data/                        # 数据层
│   │   ├── Model/                   # 数据模型
│   │   │   └── Models.swift         # 所有数据模型定义
│   │   │
│   │   ├── Network/                 # 网络层
│   │   │   ├── APIService.swift     # API 服务,封装所有网络请求
│   │   │   ├── AuthInterceptor.swift # 请求拦截器,自动添加 JWT token
│   │   │   └── TokenManager.swift   # Token 管理,使用 Keychain 安全存储
│   │   │
│   │   ├── Local/                   # 本地存储
│   │   │   └── CoreDataManager.swift # Core Data 管理器
│   │   │
│   │   └── Repository/              # 仓储层
│   │       ├── AuthRepository.swift         # 认证仓储
│   │       ├── BettingPlanRepository.swift  # 对赌计划仓储
│   │       └── CheckInRepository.swift      # 打卡仓储
│   │
│   ├── UI/                          # UI 层
│   │   ├── Auth/                    # 认证相关界面
│   │   │   ├── LoginViewController.swift
│   │   │   ├── LoginViewModel.swift
│   │   │   ├── RegisterViewController.swift
│   │   │   └── RegisterViewModel.swift
│   │   │
│   │   ├── Main/                    # 主界面
│   │   │   ├── MainTabBarController.swift
│   │   │   └── HomeViewController.swift
│   │   │
│   │   ├── Plans/                   # 计划相关界面
│   │   │   └── PlansViewController.swift
│   │   │
│   │   ├── CheckIn/                 # 打卡相关界面
│   │   │   └── CheckInViewController.swift
│   │   │
│   │   └── Profile/                 # 个人资料界面
│   │       └── ProfileViewController.swift
│   │
│   └── WeightLossBetting.xcdatamodeld/  # Core Data 模型文件
│
└── README.md                        # 本文件
```

## 技术栈

### 核心框架
- **Swift 5.9+**: 开发语言
- **UIKit**: UI 框架
- **MVVM**: 架构模式

### 网络层
- **Alamofire 5.8**: HTTP 网络请求库
- **JWT**: 身份认证

### 本地存储
- **Core Data**: 本地数据库,用于缓存和离线支持
- **KeychainAccess**: 安全存储 Token

### 第三方服务
- **Apple Push Notification service**: 推送通知
- **Stripe SDK**: 支付集成
- **Kingfisher**: 图片加载和缓存
- **Charts**: 进度图表展示

## 架构设计

### MVVM 架构

```
View (ViewController) ←→ ViewModel ←→ Repository ←→ API/Database
```

- **View**: UIViewController,负责 UI 展示和用户交互
- **ViewModel**: 业务逻辑处理,数据转换
- **Repository**: 数据源管理,统一网络和本地数据访问
- **APIService**: 网络请求封装
- **CoreDataManager**: 本地数据库管理

### 数据流

1. **网络请求流程**:
   ```
   ViewController → ViewModel → Repository → APIService → Backend API
   ```

2. **数据缓存流程**:
   ```
   APIService → Repository → CoreDataManager → Core Data
   ```

3. **离线支持流程**:
   ```
   ViewController → Repository → CoreDataManager (保存到离线队列)
   网络恢复 → Repository → 同步离线数据到服务器
   ```

## 核心功能

### 1. 认证功能
- ✅ 用户登录 (邮箱/密码)
- ✅ 用户注册
- ✅ JWT Token 管理
- ✅ 自动 Token 刷新
- ✅ Google 第三方登录（需要配置 Google 构建变量和后端 Client ID）

### 2. 对赌计划
- ✅ 创建对赌计划
- ✅ 查看计划列表
- ✅ 查看计划详情
- ✅ 接受对赌计划
- ✅ 邀请功能
- ✅ 取消/拒绝计划

### 3. 打卡功能
- ✅ 创建打卡记录
- ✅ 查看打卡历史
- ✅ 查看进度统计
- ✅ 离线打卡支持
- ✅ 照片上传
- ✅ 进度统计展示（图表视觉仍需真机验收）

### 4. 支付功能
- ✅ 查看账户余额
- ✅ 查看交易历史
- ✅ Stripe PaymentSheet 充值（Webhook 入账）
- ✅ Stripe Connect Express 提现（Webhook 更新状态）

### 5. 通知功能
- ✅ APNs 注册、通知接收、点击跳转
- ✅ 服务端 APNs Provider API 发送逻辑（需要配置 APNs 凭证）
- ✅ 通知权限请求

## 安装和运行

必须打开 `WeightLossBetting.xcworkspace`，不要直接打开 `WeightLossBetting.xcodeproj`；后者不会加载 CocoaPods，编译时会出现 `no such module Alamofire` 等误导性错误。

```bash
cd ios
pod install
open WeightLossBetting.xcworkspace
```

模拟器使用本地后端时，将 `API_BASE_URL` 设置为 `http://127.0.0.1:8000`；真机不能使用 127.0.0.1，应改成同一局域网中的开发机地址。

### 前置要求
- Xcode 15.0+
- iOS 14.0+
- CocoaPods 1.12+

### 安装步骤

1. **安装 CocoaPods** (如果尚未安装):
   ```bash
   sudo gem install cocoapods
   ```

2. **安装依赖**:
   ```bash
   cd ios
   pod install
   ```

3. **打开项目**:
   ```bash
   open WeightLossBetting.xcworkspace
   ```
   
   ⚠️ **注意**: 必须打开 `.xcworkspace` 文件,而不是 `.xcodeproj` 文件

4. **配置 Google 登录**:
   - 在 App Target 的 Build Settings 设置 `GOOGLE_CLIENT_ID`
   - 设置 `GOOGLE_REVERSED_CLIENT_ID`，并替换默认占位符

5. **配置后端 API 地址**:
   - 打开 `Data/Network/APIService.swift`
   - 修改 `baseURL` 为实际的后端 API 地址

6. **运行项目**:
   - 选择目标设备或模拟器
   - 点击 Run 按钮或按 `Cmd + R`

## 配置说明

### API 配置
在 `APIService.swift` 中配置后端 API 地址:
```swift
private let baseURL = "https://your-api-domain.com/api"
```

### Google 登录配置
1. 在 App Target 的 Build Settings 配置 `GOOGLE_CLIENT_ID`。
2. 配置 `GOOGLE_REVERSED_CLIENT_ID`，它会写入回调 URL Scheme。
3. 后端配置 `GOOGLE_CLIENT_IDS`，至少包含 iOS 使用的 Client ID。

### Stripe 配置
在实现支付功能时,需要配置 Stripe 的 Publishable Key

## 开发指南

### 添加新功能

1. **创建数据模型** (如果需要):
   ```swift
   // 在 Data/Model/Models.swift 中添加
   struct NewModel: Codable {
       let id: String
       let name: String
   }
   ```

2. **添加 API 接口**:
   ```swift
   // 在 Data/Network/APIService.swift 中添加
   func getNewData(completion: @escaping (Result<NewModel, Error>) -> Void) {
       session.request("\(baseURL)/new-endpoint", method: .get)
           .validate()
           .responseDecodable(of: APIResponse<NewModel>.self) { response in
               self.handleResponse(response, completion: completion)
           }
   }
   ```

3. **创建 Repository**:
   ```swift
   // 创建 Data/Repository/NewRepository.swift
   class NewRepository {
       static let shared = NewRepository()
       private let apiService = APIService.shared
       
       func fetchData(completion: @escaping (Result<NewModel, Error>) -> Void) {
           apiService.getNewData(completion: completion)
       }
   }
   ```

4. **创建 ViewModel**:
   ```swift
   // 创建 UI/New/NewViewModel.swift
   class NewViewModel {
       private let repository = NewRepository.shared
       
       func loadData(completion: @escaping (Result<NewModel, Error>) -> Void) {
           repository.fetchData(completion: completion)
       }
   }
   ```

5. **创建 ViewController**:
   ```swift
   // 创建 UI/New/NewViewController.swift
   class NewViewController: UIViewController {
       private let viewModel = NewViewModel()
       
       override func viewDidLoad() {
           super.viewDidLoad()
           loadData()
       }
       
       private func loadData() {
           viewModel.loadData { result in
               // 处理结果
           }
       }
   }
   ```

### 代码规范

- 使用 Swift 命名规范
- 类名使用大驼峰 (PascalCase)
- 变量和函数名使用小驼峰 (camelCase)
- 使用 `// MARK: -` 组织代码
- 添加必要的注释

### Git 提交规范

- `feat`: 新功能
- `fix`: 修复 bug
- `refactor`: 重构代码
- `style`: 代码格式调整
- `docs`: 文档更新
- `test`: 测试相关

## 待实现功能

### 高优先级
- [x] Google 第三方登录
- [x] 进度统计展示（生产视觉验收待完成）
- [x] Stripe PaymentSheet 充值与 Stripe Connect 提现链路（需要配置真实环境密钥并完成联调）
- [x] 推送通知服务端完整实现（部署前需配置 APNs/FCM 凭证）

### 中优先级
- [x] 计划邀请功能
- [x] 评论和社交功能
- [x] 排行榜
- [x] 勋章系统

### 低优先级
- [ ] 深色模式支持
- [ ] 多语言支持
- [ ] 动画效果优化
- [ ] 单元测试
- [ ] UI 测试

## 与 Android 客户端对比

| 功能 | Android (Kotlin) | iOS (Swift) |
|------|-----------------|-------------|
| 架构模式 | MVVM | MVVM |
| 网络库 | Retrofit | Alamofire |
| 本地数据库 | Room | Core Data |
| 依赖注入 | Hilt | 手动注入 |
| 图片加载 | Coil | Kingfisher |
| 图表库 | MPAndroidChart | Charts |
| 推送通知 | FCM | APNs |

## 常见问题

### Q: 为什么要使用 Core Data 而不是 Realm?
A: Core Data 是 Apple 官方框架,与 iOS 系统深度集成,稳定性好,适合本项目的缓存和离线需求。

### Q: 为什么选择 Alamofire 而不是原生 URLSession?
A: Alamofire 提供了更简洁的 API,内置请求拦截器、自动重试等功能,开发效率更高。

### Q: 如何处理 Token 过期?
A: 使用 `AuthInterceptor` 自动检测 401 错误,调用刷新 Token API,然后重试原请求。

### Q: 离线数据如何同步?
A: 离线时数据保存到 Core Data 的离线队列,网络恢复后自动调用 `syncOfflineCheckIns` 同步到服务器。

## 参考资料

- [Swift 官方文档](https://swift.org/documentation/)
- [Alamofire 文档](https://github.com/Alamofire/Alamofire)
- [Core Data 编程指南](https://developer.apple.com/documentation/coredata)
- [Apple UserNotifications](https://developer.apple.com/documentation/usernotifications)
- [Stripe iOS SDK](https://stripe.com/docs/mobile/ios)

## 联系方式

如有问题,请联系开发团队或提交 Issue。
# 构建入口

项目使用 CocoaPods 管理 Alamofire、Google Sign-In、Stripe 等依赖。构建或运行时必须打开 `WeightLossBetting.xcworkspace`，不要直接构建 `WeightLossBetting.xcodeproj`；否则会出现 `no such module 'Alamofire'` 等依赖缺失错误。

```bash
xcodebuild -workspace WeightLossBetting.xcworkspace \
  -scheme WeightLossBetting -configuration Release \
  -sdk iphonesimulator CODE_SIGNING_ALLOWED=NO build
```
