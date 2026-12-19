# 后台管理端

## 启动和访问

后台页面由 FastAPI 同源提供：

```text
http://localhost:8000/admin/
```

数据库升级后，先注册一个普通用户，再在 backend 目录执行：

```powershell
python scripts/create_admin.py user@example.com
```

之后使用这个账号登录后台。普通用户登录移动端仍然可以使用，但访问 `/api/admin/*` 会返回 `403`。

## 当前模块

| 模块 | 能力 | 边界 |
| --- | --- | --- |
| 总览 | 用户、进行中计划、待审核打卡、待处理争议、逾期争议、结算数量 | 统计只读 |
| 用户 | 按邮箱或昵称查询账号和角色 | 当前版本不在后台修改用户资料 |
| 计划 | 按状态查看对赌计划、赌金和期限 | 不直接改计划状态和冻结资金 |
| 打卡审核 | 通过或驳回异常打卡，记录管理员 ID | 审核结果仍影响排行榜和进度统计 |
| 争议处理 | 查看争议、标记处理中/解决/驳回、写处理备注；显示 48 小时 SLA 截止时间和逾期标记；已解决后可执行一次性站内补偿或 Stripe 原路退款 | 通过资金接口记账，不允许直接改余额 |
| 订单中心 | 按类型、状态和外部支付号检索所有资金订单，展示用户、金额、支付渠道标识和关联计划/结算 | 只读，不能从后台直接改订单或余额 |
| 资金结算 | 查看结算分配、交易流水、用户可用/冻结余额 | 只读，不能从后台直接改余额 |
| 审计日志 | 查看后台审核和争议处理动作 | 日志只能由服务端写入 |

后台还提供提现异常恢复入口：当 Stripe Transfer 已成功但 Payout 创建中断时，交易会进入“待重试出款”队列，管理员可以在资金页面直接重试或对账；操作会写入审计日志，重复操作具有幂等保护。

订单中心使用 `/api/admin/orders`，每条记录对应一条不可删除的 `transactions` 流水。支持 `type`、`status`、`stage`、`user_id`、`external_id`、`limit` 和 `offset` 筛选；`stage` 可定位 `transfer_pending`、`payout_pending`、`awaiting_webhook`、`completed` 和 `failed`。充值、提现等外部支付订单会同时保留 Stripe PaymentIntent/Transfer 标识和幂等键，便于对账与追溯。

邀请 API 返回 `delivery_status`：已注册用户为 `in_app` 或 `pending_delivery`，未注册用户在 SMTP 未配置时为 `pending_delivery`，邮件成功后为 `sent`，失败为 `failed`。`invite_sent` 表示邀请记录已创建，不等同于邮件送达。

管理员可通过 `/api/admin/invitations` 按邀请状态、投递状态和邮箱检索邀请生命周期；接口不返回完整邀请令牌，避免后台列表成为链接泄露面。

增长漏斗使用 `/api/admin/growth/funnel`，页面分成两套口径：`share_funnel` 按成果令牌统计成果卡生成、系统分享、成果页访问、鼓励、CTA 和打开注册表单；`user_funnel` 按被归因用户统计完成注册、首次充值、首次创建计划、发出邀请、接受邀请、首次参与计划、计划正式激活和首次打卡；`cohort_funnel` 固定统计本周期内通过成果分享注册的同一批用户，后续事件必须发生在注册之后。`cross_funnel.registered_users_per_share` 用于观察每个成果分享带来的平均注册用户数。增长页面同时展示 `/api/admin/growth/funnel/by-source` 的渠道质量拆分，以及 `/api/admin/growth/funnel/by-share` 的成果分享质量拆分，分别按 `source + campaign` 和具体成果令牌对比注册后的首充、首个计划、发出邀请、接受邀请、计划激活和首次打卡；成果级接口按最近生成时间排序，并支持 `limit/offset` 分页。旧版 `stages` 和 `conversion_rates` 字段保留兼容性，新增字段用于正式分析。

一次性增长事件带有数据库唯一幂等键，覆盖注册、首充、首次创建/参与计划、计划激活和首次打卡；公开支持动作必须携带匿名访客标识。成果页和 OG 图片默认 `noindex`、禁止归档并使用 `no-store` 缓存策略，用户可以在计划详情中撤销成果链接。

移动端也提供交易所有者级别的恢复接口：充值页面中断后调用 `GET /api/payments/transactions/{transaction_id}/resume`；提现异常时调用 `POST /api/payments/withdraw/{transaction_id}/retry` 或 `POST /api/payments/withdraw/{transaction_id}/reconcile`。这些接口会校验交易归属，只能处理当前用户自己的待恢复提现，不能替代 Webhook 的最终入账/出款状态确认。

### 状态边界

- 打卡审核只允许 `pending -> approved/rejected`，已处理记录不能从后台重复改写。
- 争议允许 `pending -> under_review/resolved/rejected`，`under_review -> resolved/rejected`；`resolved` 和 `rejected` 为终态。
- 新投诉默认生成 `review_due_at`（默认 48 小时）；后台首页统计 `overdue_disputes`，列表返回 `is_overdue`，当前不自动升级管理员。
- 争议状态更新接口只处理争议记录和审计日志；补偿必须走独立的资金接口，避免状态按钮直接改余额。
- 争议补偿只允许在 `resolved` 后执行；金额、原因、管理员、补偿流水号和时间都会留痕，重复请求不会重复入账。
- 争议补偿金额不能超过该计划单个用户的赌金，并受 `ADMIN_MAX_REFUND_AMOUNT` 全局上限约束；Stripe 原路退款还不能超过原充值金额。
- 站内补偿是应用内余额入账；Stripe 原路退款必须绑定已完成充值交易，不会再次增加应用内余额。外部退款号和状态由 Webhook 更新；若外部退款失败，后台可改走站内补偿，系统会保留失败记录和反向冲销账本。
- Stripe 原路退款处于 `pending` 时，后台不能切换站内补偿；接口会明确返回处理中，只有确认失败后才允许兜底，避免双赔。
- 财务页会同时展示补偿对应的负向平台账本分录，避免只看用户流水造成账实不一致。

## 权限原则

管理员权限由 `users.role` 字段控制，迁移 `010_add_user_role` 为历史用户设置 `user` 默认值。后台接口每次从数据库读取当前用户角色，令牌本身不携带可伪造的管理员标记。

## 登录与安全配置

- Google 登录必须配置 `GOOGLE_CLIENT_IDS`。服务端会校验 Google ID Token 的签名、`aud`、`iss`、有效期、已验证邮箱和稳定 `sub`，并把 `sub` 写入用户账号，避免仅凭邮箱建立身份。
- Android、iOS 使用的 OAuth Client ID 写入逗号分隔的 `GOOGLE_CLIENT_IDS`；网页成果页登录单独配置 `GOOGLE_WEB_CLIENT_ID`，避免把移动端 Client ID 当作浏览器 Client ID。生产环境不要使用示例值。
- 浏览器写请求会校验 `Origin`/`Referer` 是否属于 `ALLOWED_ORIGINS`；移动端无来源头的 Bearer 请求仍可正常调用。
- `SECRET_KEY`、Stripe 密钥、Firebase 凭据和数据库连接串必须通过生产环境变量配置，不能沿用 `.env.example` 中的占位值。
- 生产/预发布环境必须关闭 `DEBUG`，并默认关闭 Swagger、ReDoc 和 OpenAPI 文档，避免暴露完整接口侦察面。
- 服务统一返回 Referrer、Permissions、Cross-Origin-Opener/Resource 等安全响应头，后台页面不允许被第三方上下文嵌入或读取资源。
