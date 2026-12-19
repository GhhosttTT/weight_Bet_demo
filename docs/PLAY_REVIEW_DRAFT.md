# Weight Bet · Google Play 审核草稿

包名为 `com.weightloss.betting`。以下文案尚未提交。按正式版本核对可用地区、币种、费用和退款条款后再发布。

## 商店简介

和好友制定减重目标，记录体重与打卡照片。现金挑战中，双方投入资金，结果决定返还金额。

## 挑战规则

两位参与者约定各自的目标和相同的投入金额。以每人投入 100 个货币单位为例，正常到期结算如下。

| 达标情况 | 参与者 A 收回 | 参与者 B 收回 | 平台收取 |
| --- | ---: | ---: | ---: |
| 两人都达标 | 100 | 100 | 0 |
| 仅 A 达标 | 200 | 0 | 0 |
| 仅 B 达标 | 0 | 200 | 0 |
| 两人均未达标 | 90 | 90 | 20 |

参与者可能损失全部投入。提前放弃时，放弃者的投入转给另一方。上线前核对双方结果不一致、逾期未确认及争议处理流程，并向参与者披露。

## Reviewer access and test instructions

This app tracks weight and supports two-person challenges with real money at stake. Each participant contributes the same amount. If only one participant reaches their goal, that participant receives both contributions. If both succeed, each receives their own contribution back. If both fail, the platform retains 10% of the combined amount and splits the remainder equally. A participant who abandons an active challenge forfeits their contribution to the other participant.

For review, use the two dedicated accounts supplied in Play Console under App access. Sign in as the first participant, create a challenge and invite the second account. Accept with the second account. Record a check-in and inspect its visibility from both accounts. Use the preconfigured completed challenges to verify each outcome above against the transaction history. Use only the review environment's test balances. No personal payment card or real transfer should be required.

## 提交前待办

- 按 [账号类型要求](https://support.google.com/googleplay/android-developer/answer/13634885) 和 [健康应用分类](https://support.google.com/googleplay/android-developer/answer/13996367) 核对组织主体。确认目标地区的 [现金竞赛规则](https://support.google.com/googleplay/android-developer/answer/9877032) 和支付机构业务资格。
- 建立隔离审核环境，准备两个可用的审核账号、测试余额和四组到期案例，实测上述步骤。审核账号只填入 Play Console。当前连通性测试实例不支持此流程。
- 核对体重、照片、账号和支付数据的收集、共享、保留及删除，完成健康应用声明、数据安全表、隐私政策和正式域名下的账户删除页面验证。
- 使用 Play 实际分发签名验证登录、邀请链接和账户删除。提供正式版本截图及可访问的客服渠道。
