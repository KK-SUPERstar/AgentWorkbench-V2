# R1–R3 架构改进实施记录（2026-12-03）

- 基线：`main@96e9de9`（`docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md` 的报告提交）。
- 范围：按报告第 4 节的交付包顺序实施；每包独立提交、独立回归。
- 验证环境：`G:\AgentWorkbench\.venv`（Python 3.12.16），`AGENT_WORKBENCH_DATA_DIR` 指向独立临时目录。
- 边界：未做真实模型请求、未改生产库、未重启线上服务；本文数字均为自动化测试与门禁结果。

## 提交序列

| 提交 | 包 | 内容 |
|---|---|---|
| `8fa3c1c` | R1 | A01 群组终态跨表一致、A03 取消分支统一通知 |
| `10e4a6d` | R2 | A02 持久化执行输入、A05 恢复闸门、A07 重试语义 |
| `5072842` | R5（第一批） | A12 启动契约坏例：`/system/info` 暴露 owner、去掉非法 `--owner`、失败诊断不再阻塞读 |
| `12faffa` | R3 | A04 内容证据判重、A06 类型化事件信封、A09 丢帧补快照 |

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

## 本轮未做 / 已知问题

- `tests/integration/test_process_lifecycle_e2e.py::test_shutdown_drains_inflight_turn` 在干净树 `96e9de9`
  上同样挂起（已用 `git stash` 对照验证），属既有缺陷，未在本轮修复。
- 未做真实模型端到端、浏览器截图、强杀恢复与并发压测。
- 报告第 6 节的"579 passed / 1 skipped"属更早提交，不作为本轮证据。