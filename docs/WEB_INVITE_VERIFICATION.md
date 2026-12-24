# 网页邀请加入验收记录

本轮在本地分支 `codex/join-flow-eca7c26` 验证。原工作区保留在 `eca7c26`。15 个候选补丁按顺序应用后，检查点 `f7446cc` 的树为 `fc8e7daab36dd44981368fc74eb51a9a13752d78`。新增实现及测试在 `0cfc43c`，无数据库结构变更。可用 `git diff f7446cc 0cfc43c -- backend` 复核，需撤销本轮功能时可在独立分支上单独 revert 该提交。

## 用户路径

- 从好友链接进入时，登录、注册和 Google 回调共用同一个交接入口。交接码的完整摘要绑定邀请 ID。查看详情和提交加入时分别核对收件人以及有效期。
- 普通登录有多份可加入邀请时先选一份。专属链接失效时不会改选其他邀请。预览只展示昵称、时间、金额和本人可用余额，未登录页面不展示金额和个人资料。
- 余额不足先显示差额。余额更新后能在原页面刷新。提交成功后提示等待好友确认。冻结、加入与邀请状态在同一事务内完成。已读回执不能覆盖已处理的状态。

## 本机复现

在 backend 目录使用已装好的 Python 依赖、Node 18 以上和 PostgreSQL 命令行工具，以普通用户执行。PG_BIN 指向含有 initdb、pg_ctl 的目录。脚本新建临时数据库，以私有 Unix 套接字访问，本机 HTTP 只监听回环地址，禁用实际消息和邮件投递。运行结束自动停库。验收写入失败的用例会故意触发一条数据库错误日志。

```sh
PG_BIN="$(pg_config --bindir)" python3 scripts/check_join.py
```

本次使用本机已有 PostgreSQL 二进制目录 `$HOME/Documents/WeightBet-PG-gjEE2Q/pginstall/bin`。测试直接执行网页返回的脚本，Node 提供简化 DOM。7 组通过。

1. 错误账号、私有预览、修改或重复使用交接码均无法继续。
2. 新账号起始可用余额为零。显示差额 5.50 元后测试夹具将模拟余额设为 9.50 元。原页刷新并加入，冻结 5.50 元，可用 4.00 元，好友确认后状态为 active。
3. 延迟的已读请求返回 409，已处理邀请无法再预览，其他邀请不被替代。
4. 同账号有两份邀请。普通入口先选择，专属链接选中较早且已读的 7.25 元邀请。体重输入不合法不提交，连续点击仅发出一次请求。
5. 上海时区下，过期邀请、已结束计划均无法加入。公开入口给出恢复提示，提交前后数据一致。
6. 测试库约束强制邀请写入失败，余额、冻结流水、计划、邀请和增长事件快照一致。
7. 同一邀请并发提交仅成功一次。两份计划合计冻结 20.25 元，分别产生一次接受事件，首次加入事件仅一次。

独立 SQLite 临时库下 135 项通过，4 条警告。使用独立测试配置，部分用例会清空测试表，务必限定到新建的临时数据库。

```sh
tmp="$(mktemp -d)"
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD" WEIGHT_BET_SKIP_DOTENV=1 \
  ENVIRONMENT=development PAYMENT_PROVIDER=demo SECRET_KEY="$(openssl rand -hex 32)" \
  DATABASE_URL="sqlite:///$tmp/unit.db" REDIS_URL=redis://127.0.0.1:1/0 \
  ALLOWED_HOSTS=127.0.0.1,testserver,deletion.test ALLOWED_ORIGINS=https://fixture.invalid \
  GOOGLE_CLIENT_IDS=fixture-not-real python3 -m pytest -q \
  tests/test_deep_link_associations.py tests/test_refresh_token_security.py \
  tests/test_reject_plan_atomicity.py tests/test_registration_foreign_keys.py \
  tests/test_invitation_model.py tests/test_google_auth_security.py tests/test_betting_plan_schema.py \
  tests/test_invitation_service.py tests/test_admin_api.py tests/test_web_account_deletion.py \
  tests/test_security_middleware.py tests/test_user_api_security.py
```

另用交接目录中的 `WeightBet-eca7c26-Integrated-Review/integrated.py` 在最终代码上复跑独立的临时 PostgreSQL 和本机 HTTP 回归。创建与接受确认、三次打卡与异常复核、三轮结算与对账、重启后登录态与历史恢复共 4 组通过。

## 未验证和下一轮

未启动 GUI、Xcode、模拟器，未测 Safari 排版、原生跳转、真实 Google 登录或第三方服务。余额更新由测试夹具完成，未发起支付、充值或外部通知。未发布或部署。此记录仅覆盖所列路径。

下轮先解决接受后等待确认的退出路径。对照三种情况验证双方看到的状态、冻结和解冻记录、通知与恢复入口是否一致，分别覆盖创建者长时间未确认、拒绝或撤销、提交后网络中断。
