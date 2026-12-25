# 计划退出与放弃的本机验收

独立分支 `codex/join-flow-eca7c26`，从 `89f58f9` 继续。保留 `f7446cc` 的 15 项本地候选、`0cfc43c` 的邀请入口和 `6fe5c90` 的本人进度查询。功能和测试在 `f17a1a7`。原主工作区仍在 `eca7c26`。

## 从详情页操作

| 确认时看到的计划 | 谁可以操作 | 传给后台的内容 |
| --- | --- | --- |
| 待接受 | 发起人撤销，受邀人拒绝 | `revoke` 或 `reject?expected_status=pending` |
| 等待确认 | 发起人确认，或取消并解冻双方资金 | `confirm` 或 `cancel?expected_status=waiting_double_check` |
| 等待确认 | 参与者退出并解冻双方资金 | `reject?expected_status=waiting_double_check` |
| 进行中 | 双方均可在核对损失金额后明确放弃 | `abandon` 请求体带 `confirmation=true` 和 `expected_status=active` |

服务端在持有计划行锁时重新读取状态并验证权限。确认和退出同时到达时，先完成的一项生效。仅明确放弃进行中的挑战才会发生净转账。解冻、转账和写入最终状态共用事务。未变更金额、期限、支付提供方或数据库结构。

- 新版详情页核对计划 ID、状态、当前账号和登录会话。同一会话连续点击只发送一次。401 提示重新登录。连接中断、冲突、服务端异常时按原计划 ID 查询本人进度，不自动重复提交。查询结果缺失或 ID 不匹配时不承诺已解冻。
- 旧版 iOS 待重试队列里的二次确认缺少当时的账号会话和状态，恢复联网后移除这类任务，保留邀请已读同步。用户需要打开最新详情重新决定。离线打卡的账号和原始日期规则保持不变。
- 建议先更新后端。旧客户端对已生效挑战的放弃请求若没有预期状态，将收到 409，需要升级后再操作。旧服务器没有本轮行锁内的状态校验。缺少预期状态的旧取消、拒绝或放弃请求仍可能跨越两个生效前状态，沿用原权限和解冻规则。当前校验不提供跨设备的全局请求去重。

## 验收记录

在项目根目录运行以下命令。Python、Node、PostgreSQL、Swift Command Line Tools 和本机 Gradle 依赖缓存均使用既有安装。若 `pg_config` 不可用，可将 `PG_BIN` 直接指向含 `pg_ctl` 和 `initdb` 的目录。

```sh
python3 backend/scripts/plan_decisions/run.py
cd backend
export PG_BIN="$(pg_config --bindir)"
python3 scripts/check_join.py
python3 scripts/check_join.py --progress
```

1. 真实 PostgreSQL、回环 HTTP 和临时账号。邀请入口 7 组、进度与资金 12 组通过。执行网页脚本时使用 Node 简化 DOM。校验并发确认与取消、退出、旧版及新版放弃，迟到重复、第三账号、超过结束时间、写入中断和断网后只读核对。每次演练独立建库。
2. 注入最后一次计划写入失败，核对计划、邀请、流水和余额快照全部未变。随后对同一个已生效计划并发两次明确放弃，一次 200、一次 409，转账仅两条记录，分别为 -7.25 元和 +7.25 元。重启 PostgreSQL 和服务后重新登录，逐项核对 3 个账号、15 个计划和各人余额。
3. 使用既有独立验收脚本 `WeightBet-eca7c26-Integrated-Review/integrated.py` 在新临时库上回归 4 组主流程。创建、接受、确认、按日打卡、审核、三轮结算、重启后刷新会话和越权拒绝均通过。结算场景沿用原模拟金额，到账 11.90 元、费用 2.10 元，只结算一次。
4. Swift 和 Kotlin 各 14 个详情场景。两端分别发出 11 次单次写入、5 次进度回查，另外 3 个场景在本地拦截。覆盖六种操作、连续点按、登录失效、同账号重新登录、第三人、阶段错误、实际断开 HTTP 连接、409、503、错误 ID 和空回执。额外验证 iOS 旧队列不再代为确认、已读只发一次，以及 Android 迟到列表响应不能覆盖新筛选。
5. 复用[邀请验收的临时 SQLite 命令](WEB_INVITE_VERIFICATION.md)，在 pytest 列表追加 `tests/test_pending_actions.py tests/test_plan_status_manager.py tests/test_settlement_choices_api.py tests/test_platform_parity.py tests/test_payment_service.py`。330 项通过，4 条 FastAPI 生命周期弃用警告。包括旧 ORM 快照与锁定状态冲突，以及关键移动端源码断言。部分测试清表，只能指向临时库。

## 证据范围与回退

移动端测试运行项目的决策及网络源码，使用回环 HTTP 夹具模拟响应，替换系统组件和登录存储。Swift 使用真实队列与内存测试存储，初始详情由夹具提供。Kotlin 使用本地缓存中的 Retrofit、OkHttp 和 Gson。控制器与 Activity 只做源码检查，Swift 另做语法解析。未构建整包，未验证真机、实际键盘和布局、真实推送、持久化队列迁移或真实支付。未上线、未推送。

下一轮优先验收两台设备分别以发起人和参与者登录，同步观察待确认页、通知弹窗返回、键盘收起、登录切换和无网时的计划列表。尤其要确认列表不会把旧缓存展示为最新资金状态。

无需数据库迁移。撤销本轮功能可在独立分支执行 `git revert f17a1a7`，保留前两轮和原始候选。回退会移除旧版放弃保护，不能将回退版本视为具备该保护的发布版本。
