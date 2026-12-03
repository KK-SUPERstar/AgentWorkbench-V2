# R1–R5 架构改进实施记录（2026-12-03）

- 基线：`main@96e9de9`（`docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md` 报告提交）。
- 范围：按报告第 4 节交付包顺序实施；每包独立提交、独立回归。
- 验证环境：`G:\AgentWorkbench\.venv`（Python 3.12.16），`AGENT_WORKBENCH_DATA_DIR` 指向独立临时目录。
- 边界：未做真实模型请求、未改生产库、未重启线上服务；本文数字均为自动化测试与门禁结果。

## 提交序列

| 提交 | 包 | 内容 |
|---|---|---|
| `8fa3c1c` | R1 | A01 群组终态跨表一致、A03 取消分支统一通知 |
| `10e4a6d` | R2 | A02 持久化执行输入、A05 恢复闸门、A07 重试语义 |
| `5072842` | R5（第一批） | A12 启动契约坏例：`/system/info` 暴露 owner、去掉非法 `--owner`、失败诊断不再阻塞读 |
| `12faffa` | R3 | A04 内容证据判重、A06 类型化事件信封、A09 丢帧补快照 |
| `6f94b82` | R4（部分） | A08 事务事件箱、A10 热路径基线测量 |
| `ac0af64` | R5 | A11 群组读模型 `GroupReadMixin` 提取 |
| `e6eba70` | R5 | A12 React 门禁口径 + 构建元数据（commit / 迁移版本 / 前端构建 / 依赖哈希） |
| `417804b` | R4 | A10 受控写线程（单元写事务移出事件循环） |
| `66827f3` | R4+R5 | A10 审计异步批量写（lag p95 237→21ms，达成 <50ms 目标）+ A11 状态写入所有权纳入门禁 |

## R1：正确收尾（A01 / A03）

- 新增 `AgentGroupRepository.terminate()`：群组、载体协作、关联 Task、待执行投递在**同一事务**收尾；
  `WHERE status NOT IN (终态)` + `rowcount` 判定保证幂等与"终态不回退"。
- 新增 `GroupOps._terminate_group()` 作为唯一终态入口，结束原因 → Task 终态映射：
  `accepted/single_speaker/max_rounds → completed`，`stopped/archived/deleted → cancelled`，
  `retry_exhausted/delivery_limit/collaboration_closed → failed`。
- 投递额度耗尽 / 协作已关闭现在也会把群组带入终态（此前留下 `group=active / collab=running / task=running`）。
- A03：`SessionWorker` 的取消分支统一经 `_notify_group_outcome()`（`runtime/group_outcome.py`），
  一次 turn 只通知一次；预算暂停单独上报 `budget_paused`。
- 回归：`tests/test_group_lifecycle_r1.py` 9 例 + `test_group_relay.py` 39 例，48 passed。

## R2：任务连续性（A02 / A05 / A07）

- 新增 `runtime/retry_context.py`：`RetryContext` / `RetryContextBuilder`，重试与恢复共用。
  正文包含原始消息 ID、用户原话、任务修订、来源投递、失败 turn、最近有效交接、继续指令。
- `recover_active_groups()` 增加人工核验闸门：`task.progress.recovery_required` 或群成员存在
  `uncertain` 外部副作用 → `recover_waiting_manual`，不新建一棒。
- 重试语义唯一：`baton_retry_decision()`（首次失败后允许 `limit` 次，第 `limit+1` 次结束；
  `retry_limit=0` 表示不允许重试；属性缺失用默认 5）；`tool_error_decision()` 与正常工具循环分开计数。
- 回归：`tests/test_group_continuity_r2.py` 11 例；与 R1 合计 59 passed。

## R3：证据与监控（A04 / A06 / A09）

- A04：`ExecutionGuard` 新增 `read_request_key()` / `content_digest()`；`note_tool_result()` 接受
  `request_key` + `content_digest`，同一读取目标且内容摘要连续达阈值才拦截。
  Pipeline 按 `call_id` 暂存原始 args（`_tool_args`）供结果回调计算证据。
- A06：`ExecutionEventRecorder` 不再用 `turn_id`/`collaboration_id` 冒充 `task_id`，
  改为从事件字段或 turn/collaboration 真实关联解析；所有事件写入统一信封
  （`event_id/kind/session/task/turn/collaboration/group/causation/revision`）；
  审计写失败改为脱敏日志 + `audit_failures` 计数。
- A09：`EventHub` 队列溢出时向该客户端发送 `resync_required`；`web/src/api/ws.ts` 识别并触发一次补快照。
  消息去重沿用稳定 `message_id` / `source_turn_id`（`timeline.ts` 已如此实现，未改）。
- 回归：新增 `tests/test_guard_evidence_r3.py`（6 例，经真实 Pipeline 回调）、
  `tests/test_ws_resync_r3.py`（2 例）；guard/h2/execution/api 相关 38 passed。

## R5 第一批：启动契约（A12 的一部分）

- `/system/info` 之前丢弃 `RuntimeState.owner`，一键启动回归 `info["owner"]` 直接 KeyError；现已序列化
  `owner` 与 `web_mode`。
- 进程级 e2e 不再传后端不接受的 `--owner`（argparse 会直接退出）。
- 失败诊断读取子进程 stdout 前先结束子进程，避免 `read()` 永久阻塞（此前一个失败用例会挂死整轮 pytest）。
- 回归：`test_standalone_start_and_session_roundtrip` 通过（8.9s）。

## 门禁

`python scripts/check_boundaries.py --strict-size`：SQL 11 站点 / 9 指纹；事件 53 / 未登记 0；
循环依赖 0；路由 171 / 缺口 0 / 豁免 14；规模：service 201、session_worker 484、manager 500 → **PASS**。

`python scripts/check_feature_parity.py`：routes 171 / ui calls（React + Flutter）/ 缺口 0 / 豁免 14 → **PASS**。

全量 `pytest -q`（排除既有挂起的 `tests/integration/test_process_lifecycle_e2e.py`）：
**640 passed / 1 skipped / 0 failed**（418s）。

## R4（部分）：可靠提交与热路径

- **A08 事务事件箱**：Migration 25 新增 `event_outbox`（`event_id` 唯一，消费者按它去重）与
  `OutboxRepository`。群组终态在写 group/collab/task/delivery 的同一事务内落 outbox 行；
  提交后由 `OutboxMixin.drain_outbox()`（`runtime/outbox.py`）认领并 emit，成功再标记 published。
  进程在"认领后未发布"之间崩溃时，启动阶段 `requeue_publishing()` 退回 pending 重发
  （只发事件，不触发模型执行）。
- **A10 先测**：`scripts/measure_hotpath.py` 基线（8 并发 / 400 次写）：
  event-loop lag p50 223ms / p95 287ms；单次写事务 p50 14.2ms / p95 19.9ms；
  取消延迟 p95 0.01ms；一次带副作用的工具调用约 6 次同步写事务。
  结论：同步 SQLite 确在热路径。
- **A10 受控写线程（保留但不默认）**：`Database(writer="thread")` 把 `execute*`
  交给专用写线程；`transaction()` 与写线程共用可重入锁，原子性与顺序不变。
  实测同步调用方在写线程下仍然阻塞等待，多一次上下文切换反而更差
  （同负载 lag p95 312ms → 434ms），因此**默认 `writer="off"`**，能力保留。
- **A10 审计异步批量写（真实改善）**：`AsyncExecutionEventWriter` 把执行审计从
  emit 热路径移到"入队 + 后台批量事务"，SQL 仍在 `ExecutionEventRepository.add_many`
  （一条多值 INSERT / 一个事务）；队列上界 10k，溢出丢最旧并累加 `dropped`；
  写失败累加 `write_failures`；关机 `AppService.shutdown()` 会 flush。
  同负载对比（8 并发 / 400 次写 + 2500 条审计）：
  - event-loop lag p50 **220→15.8ms**、p95 **237→21.0ms**（达成 <50ms 目标）
  - 取消延迟 p95 0.011→0.008ms
  - 单条审计平均耗时 12.2→15.1ms（略升，但不再占用事件循环）

## R5：维护与发布

- **A11**：群组读模型（`_group_for_collaboration` / `list_groups` / `get_group` /
  `group_detail` / `group_progress` / `group_messages` / 旧数据回填与行映射）提取到
  `runtime/group_read.py::GroupReadMixin`；`group_ops.py` 1948 → 1689 行，只留写路径与接力控制。
  SQL 指纹随文件迁移，`gate-baseline.json` 同步替换该条（不是新增 SQL 站点）。
- **A11（门禁）**：`check_boundaries.py` 新增"群组/协作/Task 状态写入所有权"规则——
  `runtime/session_worker.py` 与 `runtime/execution_pipeline.py` 不得直写
  `repo.groups.*` / `repo.collaborations.update_status` / `repo.tasks.set_status|update_progress`，
  必须回到 `group_ops` / `collaboration_ops`。规则用调用形态建模，配负例测试
  （`test_group_state_write_ownership_is_gated`）。
- **A12（门禁口径）**：`scripts/check_feature_parity.py` 现在同时扫描 React（`web/src/**`）
  与 Flutter（历史兼容证据）；`user_action`/`configuration` 路由可绑定 `web/src/` 页面，
  零缺口要求不变。本次结果：routes 171 / 缺口 0 / 豁免 14 → PASS。
- **A12（发布链）**：新增 `scripts/build_metadata.py`，生成 `build-metadata.json`
  （commit、branch、dirty、migration_version、前端 dist 的 index 哈希与资源清单、
  `requirements.lock` 哈希）；`/system/info` 读取并返回 `build` 字段，页面诊断可显示加载版本。
  该文件按构建产物处理（已加入 `.gitignore`，打包时生成）。

## 已知问题 / 未做项

- `tests/integration/test_process_lifecycle_e2e.py::test_shutdown_drains_inflight_turn` 在干净树 `96e9de9` 上同样挂起（用 `git stash` 对照确认是既有缺陷，非本次引入）。
- A11 的"仓储按域拆文件"（repositories.py 3.5k 行）未做；GroupLifecycle / RelayPlanner 未进一步拆分。当前 A11 交付的是读模型提取 + 状态写入所有权门禁。
- A10 的 `transaction()` 整体移入写线程未做（实测对同步调用方无益，已默认关闭）；`repositories.py` 里仍有多语句事务在调用线程执行，但审计这条最频繁的热路径已异步化并达标。
- 未做真实模型端到端、浏览器截图、强杀恢复与并发压测。
- 报告第 6 节的"579 passed / 1 skipped"属更早提交，不作为本轮证据。