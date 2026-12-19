# 减肥对赌 APP - Android 客户端

## 双人挑战本地内测（macOS）

在已安装 Android SDK、后端 Python 依赖和模拟器的 Mac 上，从项目根目录运行 `./scripts/android-demo.command`，或在 Finder 双击该文件。默认使用 Pixel_9_Pro_XL，可用环境变量 `WEIGHT_BET_AVD` 指定已有模拟器。脚本优先安装 `dist/Weight-Bet-local-demo.apk`，文件不存在时从源码编译调试包。只安装到本次启动的只读模拟器，需空闲端口 5580、5581 和 18080。

终端会显示 alice@example.com 和 bob@example.com 的本轮临时密码。使用邮箱登录，进入「计划」查看四个已完成案例和一个进行中的挑战。双方各有 390 模拟余额和 100 冻结金额，可以继续打卡。关闭模拟器后，本次数据库和上传的测试照片随临时目录清除。请使用虚构资料。不要输入真实银行卡。Google 登录、真实支付、推送投递和外部模型服务不在该脚本的验证范围内。模型单独启动，参见下方推荐服务联调说明。

只运行接口验收时用 `python3 scripts/local_demo.py`。该命令创建临时数据库并执行迁移，通过应用接口注册两位用户、模拟充值、创建并确认挑战、提交历史打卡和双方结算选择，检查照片上传及匿名读取限制、余额冻结、四种结算结果和重复匹配。使用历史日期模拟到期，不能验证实际定时任务。加 `--serve` 可将同一份临时数据提供给本机客户端。


## 项目概述

这是减肥对赌 APP 的 Android 原生客户端,使用 Kotlin 开发,采用 MVVM 架构模式。

### 本地 Debug 构建

没有 `app/google-services.json` 时，Debug 构建会跳过 Google Services 插件，并跳过推送 Token 注册；登录、计划、结算等核心业务仍可测试。接入真实 Firebase 推送时，再将 Firebase 控制台下载的文件放到 `android/app/google-services.json`。

```bash
cd android
bash gradlew :app:assembleDebug
```

本机访问 Google Maven 出现 TLS 错误时，已验证可在 `android/` 下用 `bash gradlew --offline --init-script gradle/google-mirror.init.gradle :app:compileDebugKotlin` 复用本机的阿里云镜像缓存。仅在信任该镜像且需要下载缺失依赖时移除 `--offline`。镜像脚本需显式指定，默认构建和 CI 仍使用官方源。

### Release 构建配置

项目使用 Android Gradle Plugin 8.11.1、Gradle 8.13 和 JDK 17。编译和目标 SDK 都是 36，最低系统版本仍是 API 24。

正式打包前设置 `PUBLIC_API_URL` 和 `PUBLIC_APP_URL` 两个 HTTPS 源地址。从仓库根目录运行 `python3 scripts/build_mobile.py check` 检查格式，运行 `python3 scripts/build_mobile.py android` 构建。无域名的未签名 Release 只用于编译检查。详见[部署手册](../docs/DEPLOYMENT_RUNBOOK.md#移动端构建)。

Release 构建支持通过环境变量注入版本号和签名信息，不要把 keystore 或密码提交到仓库：

- `ANDROID_VERSION_CODE` / `ANDROID_VERSION_NAME`
- `ANDROID_KEYSTORE_PATH`
- `ANDROID_KEYSTORE_PASSWORD`
- `ANDROID_KEY_ALIAS`
- `ANDROID_KEY_PASSWORD`

正式构建还需要从 Firebase 控制台下载 `google-services.json`，放在 `app/google-services.json`；该文件已加入 Git 忽略规则。

### Google 登录配置

Google 登录已接入 `play-services-auth`。`app/src/main/res/values/strings.xml` 中的
`weight_bet_default_web_client_id` 使用 Weight Bet Web 的公开 ID。构建时在 app 目录放入未提交的
`google-services.json`。登录成功后客户端会把 Google ID Token 交给后端 `/api/auth/google`，由后端完成身份校验。
当前 Android OAuth 客户端对应上传证书。Play 分发前核对应用签名证书，若 SHA-1 不同，需另配对应的 Android 客户端。

充值使用 Stripe PaymentSheet：客户端请求 `/api/payments/charge/intent` 获取 client secret，
PaymentSheet 完成确认后由 Stripe Webhook 更新余额。开发环境仍可使用 Demo 模式，生产环境必须配置真实 Stripe 密钥。
绑定支付方式使用 `/api/payments/setup-intent` 和 PaymentSheet，Android 页面不读取或保存完整卡号、有效期和安全码。

Android 还需要配置 `stripe_publishable_key`（建议通过未提交的 `app/src/debug/res/values/strings.xml`
或 release resource overlay 注入 `pk_test_...` / `pk_live_...`），Application 启动时会初始化 Stripe SDK。
真实环境同时配置后端 `PAYMENT_PROVIDER=stripe`、`STRIPE_SECRET_KEY` 和 `STRIPE_WEBHOOK_SECRET`。
发布构建默认禁止明文 HTTP；只有 debug 构建允许连接本地开发后端。
生产发布前请在 `app/src/main/res/values/strings.xml` 或构建资源覆盖中替换 `api_base_url`，
并将 `api.example.com` 换成实际 HTTPS API 地址。
成果页注册归因使用 `https://weightbet.app/register?ref=...` App Link；正式发布前需要将
Manifest 中的域名替换为真实域名，并在该域名部署 Android `assetlinks.json`，否则链接会回落到浏览器。
后端提供 `/.well-known/assetlinks.json` 路由，可由 `PUBLIC_APP_URL` 对应域名的反向代理转发；
生产环境必须注入发布签名证书 SHA-256 指纹 `ANDROID_APP_LINK_SHA256_CERT_FINGERPRINT`，
不能使用 debug keystore 指纹。
如果用户从成果页进入后改用 Google 登录，`ref` 会随 Google 登录请求传给后端；只有首次创建的 Google 用户会计入注册归因。
未安装 App 时，`PUBLIC_APP_URL/register?ref=...` 会打开 Web 注册回退页，注册完成后可用同一账号登录移动端。

## 技术栈

- **语言**: Kotlin
- **架构**: MVVM (Model-View-ViewModel)
- **依赖注入**: Hilt
- **网络请求**: Retrofit + OkHttp
- **本地数据库**: Room
- **异步处理**: Kotlin Coroutines + Flow
- **UI**: Material Design Components

## 项目结构

```
app/src/main/java/com/weightloss/betting/
├── data/                      # 数据层
│   ├── local/                 # 本地数据源
│   │   ├── dao/              # Room DAO
│   │   ├── entity/           # Room 实体
│   │   └── AppDatabase.kt    # 数据库配置
│   ├── remote/               # 远程数据源
│   │   ├── ApiService.kt     # API 接口定义
│   │   ├── AuthInterceptor.kt # 认证拦截器
│   │   └── TokenManager.kt   # 令牌管理
│   └── model/                # 数据模型
├── di/                       # 依赖注入模块
│   ├── NetworkModule.kt      # 网络模块
│   └── DatabaseModule.kt     # 数据库模块
├── ui/                       # UI 层
│   └── MainActivity.kt       # 主 Activity
└── WeightLossBettingApp.kt   # Application 类

```

## 主要功能

### 已实现的基础架构

1. **网络层配置**
   - Retrofit 配置
   - OkHttp 拦截器
   - JWT 令牌自动添加 (AuthInterceptor)
   - 错误处理拦截器 (ErrorInterceptor)
   - 请求重试拦截器 (RetryInterceptor)
   - API 接口定义

2. **Repository 层**
   - BaseRepository - 提供统一的错误处理
   - AuthRepository - 认证相关操作
   - UserRepository - 用户信息管理
   - BettingPlanRepository - 对赌计划管理
   - CheckInRepository - 打卡记录管理
   - PaymentRepository - 支付操作
   - SocialRepository - 社交功能

3. **网络结果封装**
   - NetworkResult - 统一的网络请求结果类型
   - NetworkException - 自定义网络异常类型
   - ErrorResponse - API 错误响应模型

4. **本地数据库配置**
   - Room 数据库
   - 用户、计划、打卡实体
   - DAO 接口

5. **依赖注入**
   - Hilt 配置
   - 网络模块 (NetworkModule)
   - Repository 模块 (RepositoryModule)
   - 数据库模块 (DatabaseModule)

6. **数据模型**
   - 认证相关模型
   - 用户相关模型
   - 对赌计划模型
   - 打卡记录模型
   - 支付相关模型
   - 社交功能模型

## 构建和运行

### 前置要求

- 支持 AGP 8.11.1 的 Android Studio 或命令行工具
- JDK 17
- Android SDK Platform 36 和 Build Tools 35.0.0
- Gradle 8.13（仓库提供 Wrapper）

### 构建步骤

1. 克隆项目
```bash
git clone <repository-url>
cd android
```

2. 在 Android Studio 中打开项目

3. 同步 Gradle 依赖

4. 启动隔离的本地后端。在项目根目录打开单独的终端，使用已安装后端依赖的 Python 环境，确认没有加载正式凭据。

```bash
cd backend
QA_DIR=$(mktemp -d)
export DATABASE_URL="sqlite:///$QA_DIR/qa.db" PAYMENT_PROVIDER=demo ENVIRONMENT=development
export SECRET_KEY=$(openssl rand -hex 32)
python3 -m alembic upgrade head && python3 -m uvicorn app.main:app --host 127.0.0.1 --port 18080
```

5. 连接测试设备或启动模拟器，在另一个终端运行 `adb reverse tcp:18080 tcp:18080`，然后在 Android Studio 点击 Run。多台设备时使用 `adb -s 设备序列号 reverse tcp:18080 tcp:18080`。只使用虚构测试资料。

### 推荐服务联调

可在独立终端启动本机模型 `llama-server -m "$MODEL_PATH" -c 4096 --parallel 1 --host 127.0.0.1 --port 8001`。先把 MODEL_PATH 设置为已有兼容 GGUF 文件的路径。使用虚构账户登录，打开「管家」，检查后端推荐接口返回 200 并显示内容。首次生成可能超过 30 秒。缓存命中只能验证读取和展示，不能验证冷启动耗时。调试模型输出仅用于接口联调。

## API 配置

调试包通过设备回环地址访问本机服务。结束时运行 `adb reverse --remove tcp:18080` 并停止本地服务。正式包使用独立的 HTTPS 域名，参见 [部署手册](../docs/DEPLOYMENT_RUNBOOK.md)。

## 下一步开发计划

1. 实现认证功能 UI
2. 实现用户信息管理 UI
3. 实现对赌计划功能 UI
4. 实现打卡功能 UI
5. 实现支付功能 UI
6. 实现社交功能 UI

## 注意事项

- 确保后端 API 服务已启动
- 模拟器需要配置网络代理才能访问外网
- 真机测试时需要确保设备和服务器在同一网络

## 许可证

MIT License


## 网络层架构说明

### 拦截器链

网络请求按以下顺序经过拦截器处理:

1. **RetryInterceptor** - 请求重试
   - 自动重试失败的请求(最多3次)
   - 使用指数退避策略
   - 仅对超时和服务器错误重试

2. **AuthInterceptor** - 认证
   - 自动添加 JWT 令牌到请求头
   - 跳过登录/注册等认证请求

3. **ErrorInterceptor** - 错误处理
   - 统一处理 HTTP 错误响应
   - 将错误码转换为自定义异常类型
   - 解析服务器返回的错误信息

4. **LoggingInterceptor** - 日志记录
   - 记录请求和响应详情
   - 仅在 Debug 模式下启用

### Repository 层设计

Repository 层负责:
- 封装网络请求逻辑
- 统一错误处理
- 提供类型安全的 API
- 管理令牌存储

所有 Repository 继承自 `BaseRepository`,使用 `safeApiCall` 方法执行网络请求:

```kotlin
suspend fun getUserProfile(userId: String): NetworkResult<User> {
    return safeApiCall { apiService.getUserProfile(userId) }
}
```

### 错误处理

网络请求的错误通过 `NetworkException` 类型表示:

- `NetworkError` - 网络连接失败
- `ServerError` - 服务器错误 (5xx)
- `UnauthorizedError` - 未授权 (401)
- `ValidationError` - 数据验证失败 (400, 422)
- `TimeoutError` - 请求超时
- `UnknownError` - 未知错误

使用示例:

```kotlin
when (val result = authRepository.login(request)) {
    is NetworkResult.Success -> {
        // 处理成功
        val user = result.data.user
    }
    is NetworkResult.Error -> {
        // 处理错误
        when (result.exception) {
            is NetworkException.UnauthorizedError -> {
                // 显示"用户名或密码错误"
            }
            is NetworkException.NetworkError -> {
                // 显示"网络连接失败"
            }
            else -> {
                // 显示通用错误信息
            }
        }
    }
    is NetworkResult.Loading -> {
        // 显示加载状态
    }
}
```

### 请求重试机制

RetryInterceptor 实现了自动重试机制:
- 最多重试 3 次
- 初始退避时间 1 秒
- 每次重试时间翻倍 (1s, 2s, 3s)
- 仅对超时和服务器错误 (5xx) 重试
- 客户端错误 (4xx) 不重试

### 令牌管理

TokenManager 使用 Android Keystore-backed EncryptedSharedPreferences 加密存储令牌，并在升级时迁移旧 DataStore:
- 访问令牌 (Access Token)
- 刷新令牌 (Refresh Token)

当访问令牌过期时,应用应调用 `AuthRepository.refreshToken()` 获取新令牌。

