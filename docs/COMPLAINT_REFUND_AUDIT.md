# 投诉与退款业务审计

## 结论

投诉处理已经从“改争议状态”升级为可追踪的资金处理流程。后台只能对 `resolved` 争议执行一次最终处理，支持两种互斥路径：

| 处理方式 | 用户侧结果 | 平台账本 | 外部支付 |
| --- | --- | --- | --- |
| `balance_credit` | 增加站内可用余额 | 负向 `dispute_compensation` | 不调用 Stripe |
| `stripe_original` | 原支付方式退款，不增加站内余额 | 负向 `dispute_refund` | 调用原充值 PaymentIntent 的 Refund |

两种路径都写入退款流水、争议记录和管理员审计日志，并使用争议级幂等键防止重复点击。

## 状态和异常边界

1. `pending/under_review/rejected` 争议不能退款。
2. 原路退款必须指定同一用户已完成的充值交易，并且金额不能超过该充值金额。
3. 所有投诉补偿金额还不能超过该计划单个用户的赌金，并受 `ADMIN_MAX_REFUND_AMOUNT` 全局上限约束。
4. Stripe `refund.created`：先记录退款已创建；`succeeded`：退款交易完成，用户端显示原路退款已完成。
5. Stripe `pending`：退款交易保持处理中，用户端不能看到“已入余额”。
6. Stripe `pending` 时后台不能切换站内补偿；只有确认 `failed/canceled` 后才允许兜底，避免双赔。
7. Stripe `failed/canceled`：退款交易标记失败，补偿分录用正向 reversal 冲销；后台可以改走站内补偿。
8. 旧 Stripe 退款的迟到 Webhook 不得覆盖后续已经完成的站内补偿。
9. 同一 Webhook 重放不会重复冲销；同一争议重复后台请求只返回既有处理结果。
10. 通知发送失败不会回滚已经完成的资金事务，后台日志保留失败信息。

## 投诉时限与运营兜底

- 新投诉会写入 `review_due_at`，默认 SLA 为 48 小时，可通过 `DISPUTE_SLA_HOURS` 配置。
- 后台首页返回 `overdue_disputes`，争议列表返回 `is_overdue`；已解决/已驳回的历史案件不会继续计入逾期。
- 用户侧结算状态同步返回 `dispute_review_due_at`，iOS/Android 会展示预计处理截止时间。
- 当前是可观测的逾期标记，尚未自动升级到指定管理员或自动发送催办通知；生产运营需要配置定时巡检或后续接入告警。

## 仍需上线前人工完成

- 使用 Stripe test mode 的真实 PaymentIntent 做一次成功、pending、failed、Webhook 重放验收。
- 配置并验证生产 `STRIPE_WEBHOOK_SECRET`，确认反向代理不会丢失 `Stripe-Signature`。
- 明确财务政策：高金额是否需要双管理员审批和投诉升级规则；当前系统有单笔上限和 SLA 逾期标记，但没有双人审批和自动升级。
- 确认退款/补偿政策、隐私政策和用户协议符合实际运营地区法律要求。
