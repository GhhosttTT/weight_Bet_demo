# Weight Bet 上线清单

## 注册和付款入口

| 页面 | 用途 | 付费时机 |
| --- | --- | --- |
| [Google 付款中心](https://payments.google.com/gp/w/home/paymentmethods) | 管理付款资料与银行卡 | 单独添加卡不会支付开发者注册费 |
| [Google Play Console](https://play.google.com/apps/publish/signup) | 注册 Android 开发者并提交应用 | [一次性 25 美元](https://support.google.com/googleplay/android-developer/answer/6112435?hl=zh-Hans)，可用受支持的信用卡或借记卡 |
| [Render 账单](https://dashboard.render.com/billing) | 为工作区添加付款方式 | 本工作区创建免费服务时要求验卡。[1 美元验证款会退回](https://render.com/pricing) |
| [Render 连接测试](https://render.com/deploy?repo=https://github.com/GhhosttTT/weight_Bet_demo/tree/render-check-6b80ae5) | 使用独立 Git 分支创建新加坡 Free Web 实例 | 只有一项免费计算资源，超出工作区流量或构建额度可能计费。请勿把测试页面当成正式环境 |
| [Firebase](https://console.firebase.google.com/project/weight-bet/overview) | 管理移动应用配置和推送 | 已建项目，[Spark 免绑卡](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans?hl=zh-cn) |
| [Apple Developer](https://developer.apple.com/cn/help/account/membership/enrolling-in-the-app/) | iOS 签名和 App Store 发布 | 中国大陆通过 Apple Developer App 注册，每年 688 元，自动续订。按 Apple 账户支持的方式付款 |
| [阿里云国内站](https://account.aliyun.com/register/qr_register.html) | 使用大陆手机号注册并选购服务器 | 可替代 Render，无需重复购买服务器 |

本项目有一方获得双方投入资金的规则。付款前先核对 [Google Play 现金竞赛限制](https://support.google.com/googleplay/android-developer/answer/9877032?hl=zh-Hans)、[开发者账号类型要求](https://support.google.com/googleplay/android-developer/answer/13634885?hl=zh-Hans)和 [Stripe 禁止业务](https://stripe.com/legal/restricted-businesses)。暂不启用真实收款。

## 构建记录

- 仓库默认测试集通过 799 项，含部署包、地址校验、打卡照片、注册外键和网页注销测试
- 下面的已签名 APK、AAB 是旧版 API 34 的本地构建，含占位地址，不可上传。保留路径及校验值用于辨认
- Firebase Android 配置：已下载并放入 `android/app/google-services.json`；该文件被忽略，不提交到 Git
- Android signed APK：`android/app/build/outputs/apk/release/app-release.apk`
- Android signed APK SHA-256：`ae67a38b2fc9f7f51d8672ade0a4664b78da9d9ad157fea69407630a0bcf797a`
- Google Play AAB：`android/app/build/outputs/bundle/release/app-release.aab`
- Google Play AAB SHA-256：`28afb692a38b1edb39cb8028a5133d4ce25c427bbbe24eb14711de28c96a309f`
- APK 签名校验：`apksigner verify --verbose` 通过（v2，1 signer）
- iOS Release：本地真机架构归档 `ios/build/WeightLossBetting.xcarchive` 构建成功，未签名
- Android CI 使用 JDK 17。iOS CI 使用 macOS 和 CocoaPods，构建模拟器版本并保存测试结果包
- 后端独立发布包 `dist/weight-bet-backend-production-20261212.tar.gz` 已在本机隔离环境用 Python 3.12.16、PostgreSQL 16.16 和 Redis 7.4.12 测试。通过预检、重复迁移、邮箱注册、重启后登录、令牌刷新、资料读取和账号注销。Google 首次及重复登录使用模拟身份。真实 OAuth、容器启动、云端存储和生产域名仍未验证
- 发布包 SHA-256 为 `854591c109fdea575e4c2c47b0593d850adf076f82b0a6fbac0e36428ee6232d`，含注册外键修复和中英文网页注销入口
- `/delete-account` 已用本地 Chrome 在 1280 像素中文桌面和 390 像素英文移动视口验证。取消、重新登录、二次确认、删除和旧登录凭证失效均通过。正式域名部署后再向 Play Console 提交[账户删除网址](DEPLOYMENT_RUNBOOK.md#google-play-账户删除链接)，并确认健康数据保留依据和期限
- [Google Play 的手机应用提交要求](https://support.google.com/googleplay/android-developer/answer/11926878?hl=en)为 API 36 或更高。Android 使用 Gradle 8.13 和 AGP 8.11.1 构建 API 36 的 APK 和 AAB，未设置域名时的签名拦截验证通过。官方 Google Maven 连接失败，本地测试使用了显式指定的阿里云镜像
- 双端已在独立目录用测试域名编译，通过检查 Android APK 和 iOS Info.plist 核对了地址。新包未签名、未上传
- 本机 Xcode 16.4 仅用于开发测试。提交 App Store Connect 需要 [Xcode 26 及 iOS 26 SDK 或更高版本](https://developer.apple.com/support/upcoming-requirements/requirement-20260428a/)
- 两端发布使用相同的公开域名配置，见[构建命令](DEPLOYMENT_RUNBOOK.md#移动端构建)。正式发布前还需要真实服务、OAuth、签名和真机联调

## 需要账号持有人完成

### Google / Firebase

1. Firebase 项目 `Weight Bet` 已创建，当前使用 Spark 免费计划。
2. Android 包名 `com.weightloss.betting` 已注册，`google-services.json` 已下载并用于 Release 构建。
3. 创建 Web OAuth Client ID；如使用 Google 登录，再创建或配置 Android/iOS OAuth 客户端。
4. 将真实 Client ID 配置到 Android、iOS 和后端环境变量；不要提交私钥或服务账号 JSON。
5. [Google Play 注册](https://play.google.com/apps/publish/signup) 前核对[组织账号要求](https://support.google.com/googleplay/android-developer/answer/13634885?hl=zh-Hans)和[健康类声明](https://support.google.com/googleplay/android-developer/answer/14738291?hl=zh-Hans)，不要默认按个人账号缴费。
6. 现有双方投入资金、赢家取得资金池的规则涉及[现金竞赛政策](https://support.google.com/googleplay/android-developer/answer/9877032?hl=zh-Hans)和 [Stripe 禁止业务清单](https://stripe.com/legal/restricted-businesses)。核实资格和业务模式前，不开通真实资金收付。

### 服务器

1. [Render 账单](https://dashboard.render.com/billing) 与[阿里云国内站](https://account.aliyun.com/register/qr_register.html) 任选其一。Render 模板的 Web 是付费 Starter，免费数据库有期限，正式上线前还要落实照片持久化和备份。ECS 详见 [部署手册](DEPLOYMENT_RUNBOOK.md)。
2. 配置正式域名和 DNS，将 `PUBLIC_API_URL`、`PUBLIC_APP_URL`、`ALLOWED_HOSTS`、`ALLOWED_ORIGINS` 替换为真实值。
3. 补齐 Stripe、Google OAuth、Firebase 服务账号、邮件和日志等环境变量。
4. 先以 staging 验收；生产环境必须使用 `PAYMENT_PROVIDER=stripe` 和正式 Stripe 密钥。

### 发布签名

- Android：本机已创建并忽略 release keystore；CI 发布仍需将同一 keystore 和四个环境变量配置到 CI secrets。
- iOS：Apple Developer Team、Bundle ID、证书、Provisioning Profile、APNs Key 和 App Store Connect 信息。
- 不要把 keystore、`.p8`、服务账号 JSON、Stripe secret 或 webhook secret 提交到 Git。

## 费用估算（未支付）

- 本地测试与 Firebase Spark 可维持 0 元。只开 Google Play 的注册费为 25 美元。
- 按 [Render 公开定价](https://render.com/pricing)，当前模板选择的 Web 实例约 7 美元/月。[免费数据库仅保留 30 天](https://render.com/docs/free)，长期运行按付费 PostgreSQL 另计至少 6 美元/月，另需照片持久化和数据库存储。
- 若全年使用上述两项付费计算资源，Google Play 加这两项首年约 181 美元。加中国大陆 iOS 会员后约 181 美元加 688 元人民币。此估算未含域名、存储、流量、付费缓存、税费和交易费用。实际订单以结算页为准。
- Stripe 需要单独核实[商户地区](https://stripe.com/global)、业务资质与银行结算条件。

## 免绑卡方案评估

- Render：官方提供 Free Web Service，但当前工作区在创建服务时触发卡验证，已实际验证无法绕过。
- Koyeb：官方说明账户验证需要信用卡，不适合当前支付条件。
- PythonAnywhere：免费层只有一个低配 Web 应用，且免费账户的外连和数据库能力受限，无法直接承载本项目的 PostgreSQL + Redis 生产组合。
- [阿里云站点区别](https://www.alibabacloud.com/help/en/account/aliyun-vs-alibaba-cloud) 说明国际站不支持中国大陆手机号。使用大陆手机号可在国内站注册和实名认证，也能购买海外资源。

## 当前阻塞

- Firebase 项目和 Web、Android 上传证书、iOS OAuth 客户端已创建。仍需验证正式网页来源、Play 分发证书、真机登录和推送。参见 [审核草稿](PLAY_REVIEW_DRAFT.md)。
- Google Play 账号类型、身份验证和现金竞赛业务资格仍待确认。Apple Developer 会员及签名未完成。
- 用户反馈已在 Render 添加银行卡。测试分支 `render-check-6b80ae5` 已创建新加坡 Free Web 服务并验证 Live，健康检查地址为 `https://weight-bet-check-6b80ae5.onrender.com/health`。正式分支 `codex/production-ready-20261212` 已推送，但正式 Blueprint 尚未创建
- 尚无可验证的 ECS 主机或公网 API。注册入口已提供，尚未确认完成账号验证或采购。

