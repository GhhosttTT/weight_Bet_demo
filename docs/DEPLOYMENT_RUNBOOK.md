# Weight Bet 上线运行手册

## 当前可自动化部分

- 本机根目录的 `render.yaml` 会创建收费的正式 Web 服务。连接测试使用下方独立分支
- 后端容器：`backend/Dockerfile`
- 健康检查：`GET /health`
- 容器先检查配置，再执行 `alembic upgrade head`，最后启动 API。
- staging 与生产均要求 `PAYMENT_PROVIDER=stripe`。staging 仅用测试密钥，生产仅用正式密钥。通过配置检查不能证明商户已获准经营或真实收款成功。

## Render 连接测试

[打开独立测试分支的部署页面](https://render.com/deploy?repo=https://github.com/GhhosttTT/weight_Bet_demo/tree/render-check-6b80ae5)。该分支基于 GitHub 当时的主分支，提交为 [d8085cc](https://github.com/GhhosttTT/weight_Bet_demo/commit/d8085cc7ca49fda40c098a0da58498a7d75df5b2)。没有上传本机未提交的应用代码或密钥，也不会跟踪主分支自动发布。

工作区中只应出现 `weight-bet-check-6b80ae5` 一个新加坡 Free Web 服务。部署前先检查同名服务，避免重复创建。该实例使用临时 SQLite 和进程内缓存，重启会清空数据。只适合测试，不可收集真实用户资料或接入收款。免费实例共用工作区的[带宽和构建额度](https://render.com/docs/free)。

服务显示 Live 后，以控制台给出的实际 URL 为准。验证 `GET /health` 返回 HTTP 200、`service=weight-bet-check` 和 `status=healthy`。服务启动时使用虚构资料完成注册、登录、刷新令牌和读取资料。根路径显示检测结果。外部调用账号测试接口还需要由 Render 生成的 `X-Preview-Key`，不要粘贴密钥到聊天或写入客户端。其他业务接口关闭。

测试服务通过不能证明银行卡扣款成功或正式环境上线。正式环境使用下方部署流程。

## 首次部署顺序

1. 核实商店账号类型、现金竞赛政策和支付平台业务资格。未获准处理真实资金时不要部署收款版本。
2. 先在隔离环境验收。Render 模板目前指定付费 Starter Web、免费数据库和缓存，应用前核实价格和存储限制。模板默认 production，预发布时应先改为 staging。
3. 在部署平台提供实际域名、Google OAuth、移动端证书和支付配置。API 域名要列入 `ALLOWED_HOSTS`，前端 HTTPS 来源列入 `ALLOWED_ORIGINS`。按需另外配置推送凭据和 SMTP。
4. Render 未挂载持久磁盘。真实用户接入前需配置照片持久化、长期数据库和备份，并实测恢复。
5. 核实公网 HTTPS、`/health` 响应、登录、打卡照片读写与删除、支付回调等业务流程。健康检查仅表示进程可响应。

## Google Play 账户删除链接

应用内的「删除账户」和网页使用同一套登录和删除接口。对外发布后，使用正式 API HTTPS 域名下的 `/delete-account` 作为 [Play Console 要求的网页链接](https://support.google.com/googleplay/android-developer/answer/13327111?hl=zh-Hans)。无需安装客户端。该页面已放入正式后端包。独立的 Render 连通性测试分支不提供真实账户管理功能。

1. 从浏览器打开正式网址，核实前台显示的应用名称和商店信息一致。反向代理需要保留正式 Host，同时转发该网页与 `/api/`。
2. 如开放 Google 登录，将网站来源加入 Google OAuth 授权来源，并同时配置 `GOOGLE_WEB_CLIENT_ID` 和服务端允许的 `GOOGLE_CLIENT_IDS`。用已绑定的测试身份检查登录，新身份不得因申请删除而注册。
3. 用专用测试账户验证取消、身份校验、二次确认和旧会话失效。生产支付模式下有可用余额或冻结资金时不得直接清零注销。
4. 提交商店前核实数据保留规则。当前实现会匿名化账户、解绑 Google、撤销会话及交接凭证，但部分身体测量、交易、计划和审计记录仍关联内部编号。根据实际保留依据和期限完善隐私政策，另行核查第三方处理的数据。

## ECS / 自建 Linux 服务器

服务端需要 Linux、Docker 和支持 `--wait` 的 Compose。确认主机 SSH 指纹并加入 known_hosts。客户端需要 Python、后端依赖和 Compose。只在专用的 `.env.production` 里填写本项目所需的配置，参考 `.env.production.example`，文件权限设为 600。PostgreSQL 密码用于连接串，使用足够长的随机十六进制值。

```bash
./scripts/deploy-ecs.sh --check
```

`--check` 检查 Compose 展开后的 API 配置，不连接服务器。单独打包用 `python3 scripts/package_backend.py weight-bet-backend.tar.gz`，文件名必须尚未使用。压缩包只含后端运行文件、Docker 配置和迁移，不含密钥、测试库、照片或移动端工程。

真实部署时设置 `ECS_HOST` 及可选的 `ECS_USER`、`ECS_DIR`，运行 `./scripts/deploy-ecs.sh`。脚本把后端包和专用配置文件分开传到服务器上的私有版本目录，再启动服务并等待健康检查。旧版本目录内含当时的配置，需按密钥管理要求限制访问和留存。保持部署目录名稳定以复用数据库、缓存和照片卷。升级前备份数据库及照片。

API 默认只监听服务器回环接口的 8000 端口。需用 HTTPS 反向代理转发，保留原 Host 请求头，外部仅开放必要的端口。

生产和预发布环境必须关闭 `DEBUG`；Swagger、ReDoc 和 OpenAPI 默认只在 development 环境暴露。

向进程注入生产或预发布环境变量后，也可在 `backend/` 目录运行 `python scripts/release_preflight.py`。配置检查不向第三方发送任何数据。

## 生产环境必须人工确认的项目

- Apple Developer 账户、合同、税务和银行信息
- Google Play Console 身份验证和发行国家/地区
- Stripe 账户地区、Connect 可用性、结算币种和业务审核
- 隐私政策、用户协议、退款/争议规则以及资金结算相关法律审查
- 正式域名和 DNS 控制权

不要把以下内容提交到 Git：Stripe secret/webhook secret、Firebase service account JSON、APNs `.p8`、Google 私钥、Android signing keystore。

## 移动端构建

在仓库根目录执行 `python3 scripts/build_mobile.py check`。构建环境需单独提供后端相同的 `PUBLIC_API_URL` 与 `PUBLIC_APP_URL`。只提供公开 HTTPS 源地址，省略端口、路径和查询参数。不要将后端的整份生产环境变量导入移动端。命令仅检查地址格式，无法验证域名所有权。

1. 在受控域名上验证 API 的 `/health` 和 `/api/config/locale`。在邀请链接域名核验 `/.well-known/assetlinks.json` 与 `/.well-known/apple-app-site-association`。Google Play 托管签名时要匹配用户实际收到的应用签名证书。
2. Android 需 JDK 17、Android SDK 36、`android/app/google-services.json` 及签名设置 `ANDROID_KEYSTORE_PATH`、`ANDROID_KEYSTORE_PASSWORD`、`ANDROID_KEY_ALIAS`、`ANDROID_KEY_PASSWORD`。使用 `python3 scripts/build_mobile.py android` 生成 APK 和 AAB。API 基址为 HTTPS 源地址加 `/`，Retrofit 路径已含 `api/`。
3. iOS 需 Xcode 26 或更新版本、已安装 Pods、签名身份、描述文件和 `IOS_APPLE_TEAM_ID`。使用 `python3 scripts/build_mobile.py ios` 生成归档。iOS 的 API 基址会加上 `/api`，关联域名只使用邀请链接的主机名。
4. 构建命令不会上传、购买服务或补齐 Google 登录和支付公钥。使用实际发行签名验收登录、深链、照片、推送和账户删除后再提交。CI 临时 Firebase 配置只供编译检查。

## 语言和地区

- `GET /api/config/locale` 返回 `zh-CN` 或 `en-US`。
- 语言优先级为：用户手动选择 > 反向代理传入的 `CF-IPCountry`/`X-Country-Code` > `Accept-Language` > 中文默认值。
- IP/国家只用于展示语言，不参与权限、价格、支付币种或风控判断。
- Cloudflare/网关部署时必须正确透传 `CF-IPCountry`；未接入 GeoIP 时不要把客户端自定义 Header 当作安全依据。
- Android 启动页会在 2 秒内请求地区语言，用户在个人页选择后会持久化覆盖自动判断；iOS 会发送系统/用户语言并缓存服务端自动判断结果。
- 当前已覆盖登录、注册、底部导航和语言设置入口；其余业务页面需要按同一资源键规范继续迁移，不能继续新增硬编码中文文案。
