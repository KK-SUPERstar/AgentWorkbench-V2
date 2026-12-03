# 契约变更记录（后端修复批次）

> 范围：P1/P2/P3 后端修复（分支 `task/backend-completion-20261202-HHMMSS`，
> 基于 published main `d5545ed`）。每项标注【新增】【修改】【废弃】与前端适配要求。
> 原则：**无废弃字段**——本批次全部为收紧校验或补观测，不改变既有字段语义，
> Web 前端零适配即可继续工作；新增能力为可选增强。

## 1. WS `/events?kinds=` 枚举校验【修改：行为收紧】

- 变更：未知 kind 由「静默透传」改为**关闭码 4404** + 日志留痕。
- 兼容性：Web 前端 `WsClient` 不传 `kinds`（已核对 `web/src/api/ws.ts`），
  不受影响；Flutter 亦不传。仅当客户端显式传非法 kind 时行为变化。
- 前端适配：无（可选：修正 kinds 参数后重连）。
- 样例：`GET /events?kinds=turn_started,bogus` → 4404。
- 测试：`tests/api/test_ws_kinds_validation.py` 5/5（含 4404/4401/透传/不过滤/注册表一致）。

## 2. `EVENT_KINDS` 注册表【新增】

- 新增：`agent_workbench.api.events.EVENT_KINDS`（派生自 `events/catalog.py` 唯一登记处）。
- 用途：kinds 校验基准；前端可据此静态校验事件名拼写。
- 测试：注册表一致性断言（同上文件）。

## 3. `GET /memory/search` q 上限 200【修改：新增约束】

- 变更：`q` 超 200 字符 → 422（原无上限）。
- 兼容性：正常搜索词不受影响；超长查询词前端应截断或提示。
- 样例：见 `rest-api.md`（真实 422 体）。
- 测试：`tests/api/test_input_validation.py` 2/2（201 字符 422 / 200 字符 200）。

## 4. `POST /web-accounts` url 格式【修改：新增约束】

- 变更：`url` 非 http/https → 422。
- 兼容性：合法 URL 不受影响。
- 测试：`tests/api/test_input_validation.py`（3 个非法样例 422 / 合法样例 200）。

## 5. NOTE 写入失败可观测【新增：事件+日志，无契约字段变更】

- 变更：`_append_note` 失败不再静默：计数 + `logger.error` +
  `event_bus.emit("error", session_id, message=…)`（message 已脱敏）。
- 前端适配：无字段变更；前端如订阅 `error` 事件可显示系统消息写入失败告警。
- 测试：`tests/runtime/test_session_worker_note.py` 4/4（fail→pass，Prove-It）。

## 6. shutdown 失败可观测【新增：日志，无契约变更】

- 变更：`RuntimeManager.shutdown` 四处静默 `pass` → `logger.error`（脱敏）。
- 前端适配：无。
- 测试：`tests/runtime/test_manager_shutdown_logging.py` 4/4（Prove-It）。

## 7. `close_codex_controller` 可观测【新增：日志，无契约变更】

- 测试：`tests/api/test_accounts_close_codex.py` 3/3（Prove-It）。

## 8. Adapter 端到端集成【新增：测试】

- 新增：`tests/integration/test_adapter_e2e.py` —— 真实本地 SSE 服务器 +
  真实 adapter：流式增量 → `assistant_delta` → `turn_finished(completed)` +
  usage 落库；401 → `turn_error` 结构化失败。
- 前端适配：无契约变更；证据证明 WS 事件流真实可用。
- 测试：2/2 + 既有 `test_harness_interrupt` 6/6 联合 12/12。

## 9. WS 认证分支【新增：测试】

- 新增：`tests/api/test_ws_auth.py` —— `check_ws_token` 8 分支
  （query / access_token / Bearer / 缺失 / 错误 / 空 / 非 Bearer 头）。
- 测试：8/8。

## 10. 进程生命周期解耦【修改：shutdown 语义】

- 变更：shutdown（显式请求/父死）不再取消在途轮次，改为 graceful drain
  （宽限 = shutdown_timeout - 5s，耗尽才强杀）。
- 新增：`--owner`（desktop/web/manual）入握手文件与 `/system/info`；
  启动期孤儿握手清理（死 pid 删除）；`TurnLifecycle.drain_current`。
- 兼容性：桌面/Web 客户端无需改动即受益（任务不再被误杀）；Flutter spawn
  传 `--owner desktop` 为可选适配（L1）。
- 前端适配：见 `FRONTEND-ADAPTATION-TASKS.md` D 节（L1/L2/L3）。
- 测试：`tests/integration/test_process_lifecycle_e2e.py` 4/4（进程级：
  独立启动 / WS 关闭不杀任务 / drain 完成 / 孤儿清理）；全量 522 passed。

## 汇总

| 项 | 类型 | 前端必须适配 | 证据 |
|---|---|---|---|
| kinds 4404 | 修改 | 否 | 5/5 |
| EVENT_KINDS | 新增 | 否（可选） | 一致性断言 |
| memory q≤200 | 修改 | 否 | 2/2 |
| web-accounts url | 修改 | 否 | 2/2 |
| NOTE 错误事件 | 新增 | 否（可选订阅） | 4/4 |
| shutdown 日志 | 新增 | 否 | 4/4 |
| close_codex 日志 | 新增 | 否 | 3/3 |
| adapter e2e | 新增测试 | 否 | 12/12 |
| WS auth 测试 | 新增测试 | 否 | 8/8 |

## 11. Execution Control Plane H1.1（分支 task/execution-control-20261202）

- step_limit 语义变更【修改】：步数上限不再判轮次失败——软拦截（fatal=False）→ 检查点保存 →
  Task paused_budget（progress.control_status）→ 审批后 resume 清控制状态、新 Worker 续跑。
  loop_blocked 仍为硬拦截；repeat_blocked 两次命中才硬。
- 检查点扩展【新增】：harness_checkpoints + task_id/policy_version/reason/checksum（Migration 16）。
- 事件【新增】：execution.checkpoint.created / execution.paused_budget /
  execution.recovering / execution.resumed（已登记 events/catalog，WS 可订阅）。
- Finalization Lane【新增】：TaskService.finalize_task——仅工作区内 delete_paths 白名单，
  越界/目录/run_command 一律拒绝，逐条审计。
- 前端适配：无（增量；控制状态不破坏 Task.status 枚举）。
- 测试：tests/test_execution_control_h11.py 5/5；全量 523 passed；门禁 PASS。

> 2026-12-03 策略修订：取消总工具步数限制。源码审查中的多文件读取、搜索和工具调用
> 不因累计次数停止；守卫仅拦截同一文件/符号在结果无变化时的重复读取。群组连续失败
> 默认允许重试 5 次，第 6 次失败才以 `retry_exhausted` 停止。

## 12. Execution Control Plane H1.2（预算账本 + 进展评估）

- BudgetManager【新增】：harness_budget_accounts 账户（Task 归属，7 维：tool_calls/input_tokens/output_tokens/
  active_seconds/tool_runtime_ms/retry_count/concurrency）；原子预留事务化（并发不超额）；
  结算；snapshot DTO（每维 unit/consumed/reserved/available，前端不推算）；申请/审批
  （approve 扩容 hard_cap + extension_grant，reject 不扩容）。
- ProgressEvaluator【新增】：证据化进展（工具成功率 + 工作区版本变化 + 测试失败模式）→
  advancing/stalled/blocked/regressing/unknown；文件修改与调用次数不等同进展。
- Migration 17：harness_budget_accounts / harness_budget_events / harness_budget_grants。
- 前端适配：无（增量；snapshot 为增量 API，H4 提供 OpenAPI）。
- 测试：tests/test_budget_accounts_h12.py 6/6（并发预留/结算/耗尽/审批扩容/进展评估）；
  全量 529 passed；门禁 PASS（control_plane mixin 抽出后 manager 489 行）。

## 13. Execution Control Plane H2（Supervisor 接入 + PolicyDecisionEngine）

- PolicyDecisionEngine【新增】：统一决策 allow/warn/review/approve/partial_approve/reject/
  checkpoint_pause/deny；每条决策带原因/Task/Agent/账户/策略版本/决策时间/证据引用；
  硬上限不可绕（越界申请一律 deny；partial_approve 按头寸缩减）。
- SupervisorIntegration【新增】：只评估+申请（不自批不自改硬上限）；assessor 可注入
  （None=不可用 → 抛 SupervisorUnavailableError，绝不默认批准）；自身成本计入监督账本。
  与既有 SupervisorService（告警/问答）职责分离，文件 supervisor_integration.py。
- 前端适配：无（增量；决策/申请经 H4 API 暴露）。
- 测试：tests/test_policy_supervisor_h2.py 6/6；全量 535 passed；门禁 PASS。

## 14. Execution Control Plane H4（前端契约交付）

- REST 路由【新增】：GET /tasks/{id}/budget（账户 DTO）、GET /tasks/{id}/execution-control、
  GET /tasks/{id}/checkpoints、POST/GET /tasks/{id}/budget-requests、
  POST .../budget-requests/{rid}/approve|reject（与 Supervisor 自动申请分权）。
- OpenAPI：api/openapi/execution-control.yaml（8 路径 + 9 schema，与实现一致）。
- TypeScript DTO：shared/contracts/execution-control.ts（枚举稳定/nullable 区分）。
- 事件协议 + 接入指南 + Mock：docs/harness/EXECUTION-CONTROL-EVENTS.md
  （execution/budget/progress/guard/supervisor 事件、断线重连补拉、状态枚举、11 个 mock 场景）。
- H3（动态策略）：策略版本化由 policy_version + 审批流承载（H1.2/H2 已实现），
  Agent 级预算隔离由账户 scope（task/agent）承载；无需独立重构。
- 前端适配：零改动继续运行；新契约为纯增量。
