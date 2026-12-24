# 待确认计划与模拟资金核对

独立分支 `codex/join-flow-eca7c26` 从 `5a4dbc8` 继续，保留 `0cfc43c` 的邀请流程。代码及测试在 `6fe5c90`。未更改数据库结构。需要回退本轮功能时可在此独立分支执行 `git revert 6fe5c90`，不会重写历史。

## 使用入口和边界

在网页注册页选择“查看进度和资金记录”，或使用同源路径 `/register?progress=1` 登录。创建和接受页面也可直接核对该计划。发起人可以查看好友的减重目标并确认或取消，参与者可以退出等待。每次操作均需用户确认，网页只调用对应状态下的专用接口。未接入进行中放弃或真实支付。

沿用 [现有规则](BUSINESS_RULES.md)。未添加自动确认、倒计时取消、自动退款或催促通知。到达计划结束时间后不能再确认生效，待确认计划仍可按原规则取消或拒绝。已生效计划到期由结算流程处理。

- `GET /api/betting-plans/me/progress` 返回本人计划，待确认优先，每页 20 条。可按 `plan` 精确查询或用 `offset` 翻页。只读查询在一个数据库语句中核对计划和本人已完成流水。取消后即使参与者字段已清空，原参与人仍可凭本人的冻结流水查看结果。
- 只有冻结额和解冻额均与承诺金额匹配才展示解冻成功。缺失或金额不匹配显示待核实。生效后的结算不套用未生效的退款文案。
- 发起人二次确认的取消请求按待确认状态处理。取消、拒绝与生效前放弃任意一方解冻失败时均整体回滚。撤销和取消同步关闭邀请。没有改变费用、退回比例或结算规则。
- 网页在响应丢失后重新读取已知的计划 ID。若创建后未收到 ID，就保留结果未知提示，要求用户按时间与金额选择要核对的计划。未提供跨设备重复创建请求的全局幂等保证。
- 结算测试的准备过程改为先断言加入和确认成功，再在测试库模拟到期。旧准备过程尝试加入已到期计划并忽略错误，导致后续六项检查失败。

## 验收与复现

在 backend 目录使用既有 Python 依赖、Node 和本地 PostgreSQL。沿用[首轮的隔离测试命令](WEB_INVITE_VERIFICATION.md)，在 pytest 文件列表追加 `tests/test_pending_actions.py tests/test_plan_status_manager.py tests/test_settlement_choices_api.py`。仅使用新建临时测试库，部分测试清空表。4 条警告来自 FastAPI 生命周期接口弃用。

```sh
export PG_BIN="$HOME/Documents/WeightBet-PG-gjEE2Q/pginstall/bin"
python3 scripts/check_join.py
python3 scripts/check_join.py --progress
```

第二条脚本命令在临时库及回环 HTTP 上跑三账号、十个计划，强制第二笔解冻写入失败、并发决策、丢弃写请求响应并模拟短时离线，随后重启 PostgreSQL 和 Python 服务进程，三个账号重新登录核对余额。故障注入期间预期出现错误日志。原主流程另以交接目录 `WeightBet-eca7c26-Integrated-Review/integrated.py` 对本轮代码和独立临时库执行。以下依次是 pytest、原邀请、新进度、主流程的本机输出摘要。

```text
204 passed, 4 warnings in 6.85s
PASS wrong account, private preview, modified and reused handoffs
PASS new member refresh after simulated balance change, exact freeze and confirmation
PASS delayed read cannot reopen accepted invite or fall back to another plan
PASS real page scripts, choice, registration shortfall, viewed invite, login and confirm
PASS expiry in Asia/Shanghai and ended plan leave funds unchanged
PASS injected invitation write failure fully rolled back
PASS concurrent accepts, one freeze and event per plan, one activation
PASS lost acceptance response recovered exact waiting plan, three-account access
PASS lost creator cancellation and participant exit responses, refresh without replay
PASS past end cannot activate, existing cancellation remains available
PASS second release failure rolled back cancel, reject and pre-activation abandon
PASS lost create response blocked duplicate submission, no unrelated plan preselected
PASS revoked invitation removed from pending actions, late reject blocked
PASS concurrent confirm/exit and cancel/exit each have exactly one winner
PASS lost confirmation response recovered active state, stale cancellation blocked
PASS PostgreSQL + server restart, 3 logins, 10 plan states and wallets reconciled
PASS true HTTP create 201, invite listing/accept/confirm 200, outsider accept403, one freeze per party
PASS real HTTP 3 date-only check-ins, peer rejected abnormal record, duplicate same day400 and 3 rows
PASS true 3 rounds -> one 11.90 payout and one 2.10 platform fee, HTTP/PG wallet and ledger agree; repeats unchanged
PASS real PG restart and HTTP listener reopened; original tracked session refreshes, same settlement/wallet/history; outsider403
```

测试使用实际网页脚本和精简 DOM，未验证浏览器视觉布局、原生应用、真实 Google 登录、消息投递或线上部署。未修改进行中放弃的资金结算流程。下一轮建议优先核对移动端在确认与退出同时发生、恢复离线队列时的操作语义，防止生效前退出意图被误作生效后放弃。
