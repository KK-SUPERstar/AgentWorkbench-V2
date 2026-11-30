# H1 模块 C 报告：异常分类 / 重试 / 超时 / 守护 / 预算接入运行链路

> 范围：把上游已就绪的 `classify` / `RetryPolicy` / `ExecutionGuard` / `UsageAggregationService`
> 真正接进适配器与 SessionWorker，实现契约 `docs/harness/h1/INTERRUPT-ERROR-CONTRACT.md`
> 的 INTERRUPTED 语义、部分输出落库、`turn_errors` 持久化、重试硬边界与守护回喂。
>
> 边界：未改 `ui/`、未改 `utils/redact.py`；未新增第三方依赖；未改 A2A / 订阅 / 协作语义；
> 未破坏既有 `_finalize_cancelled` 与预算闸门；未伪造续传；未 `git add/commit/push`。

## 1. 实现位置（文件 + 类 + 方法）

### 1.1 持久化（Migration 12 + 仓储）

| 位置 | 内容 |
|---|---|
| `storage/migrations.py` | 序列新增 `(12, ...)`：`turn_errors` 表（`id/session_id/turn_id/category/code/http_status/request_id/retryable/payload_json/created_at`），索引 `idx_turn_errors_session_time(session_id, created_at)`、`idx_turn_errors_turn(turn_id)`。`(10,)`、`(11,)` 保留，`apply_migrations` 按版本幂等升级，10→11→12 平滑。 |
| `storage/repositories.py::TurnErrorRepository` | `add(session_id, turn_id, error_dict)`：落库前 `redact_obj` 再过一次脱敏；`retryable` 落 0/1；`list_by_turn(turn_id)`、`latest_for_session(session_id)`、`list_recent(limit=200)`；`_row()` 把 `retryable` 还原为 bool、`payload_json` 反序列化为 dict。仓储在 `Repositories.__init__` 挂为 `self.turn_errors`。 |

### 1.2 Service facade（只读 + 记录，不改既有方法）

`application/service.py`：

| 方法 | 说明 |
|---|---|
| `record_usage(*, session_id, provider=None, model=None, usage=None, task_id=None)` | 调 `UsageAggregationService.record_usage`；`usage` 为空直接返回（不造 0 值假记录）。按 `session` 写一行；有 `provider` 再写 `provider` scope（`scope_id=provider`）；有 `provider+model` 再写 `model` scope（`scope_id="provider:model"`）。 |
| `list_turn_errors(session_id=None, limit=50)` | 冻结签名：按 session 过滤或全量，按 `created_at DESC, rowid DESC` 截断。 |
| `latest_turn_error(session_id)` | 冻结签名：返回该 session 最近一条 `turn_errors`（dict，含 `payload`）。 |

`service.create` 注入：`runtime.usage_record_provider = service.record_usage`、
`runtime.guard_settings_provider = service.harness_guard_settings`（仿既有 `memory_record_provider` 写法，无循环导入）。

### 1.3 适配器 `adapters/pydantic_ai.py`

| 位置 | 说明 |
|---|---|
| `__init__` | 补初始化 `self._output = ""`（修真实缺陷：原先只在 `send_message` 赋值，`get_output` 早于 send 会 `AttributeError`）；同时初始化 `_last_error/_emitted_output`。 |
| 属性 `partial_text` / `emitted_output` / `last_error` | 只读：已累积文本、是否已流出任何输出、最近结构化错误。 |
| `_classify(exc)` | 带 `provider/model/session_id/turn_id` 调 `classify`。 |
| `_read_side_effects()` | 从注入的 provider 读 `SideEffectState`；**硬边界**：`self._emitted_output` 为真时强制 `has_uncertain=True`，阻断重放。 |
| `_run(message)` | `CancelledError` 不进重试：保持 `_status="cancelled"`、`emit("cancelled")`、向上抛。`RetryExhausted` 取 `last_error`；其余 `Exception` 现场 classify。失败 `emit("failed", error=<人类可读>, error_payload=<AgentError.to_dict()>)`——保留旧 `error` 键不破坏既有消费方。 |
| `_run_with_retry(message)` | `policy=RetryPolicy.from_params(params)`；`limiter=ProviderLimiters.instance().for_key(provider, base_url, params)`；`classifier` 带上下文；`side_effects=_LiveSideEffects(self._read_side_effects)`；`on_retry` 发 `adapter_retry(attempt, delay_s, category, message_zh)`。 |
| `_run_inner(message)` | 单次尝试：`PartStartEvent(TextPart)` 取首段初始内容；`PartDeltaEvent(TextPartDelta)` 取增量；`FunctionToolCallEvent` / `FunctionToolResultEvent` 转发；`AgentRunResultEvent` 取 result/usage。任一文本/工具事件置 `_emitted_output=True`。 |

`providers/factory.py`：`model_settings` 设 `max_retries=0`——关闭 SDK（openai-python）内部默认 2 次重试，重试边界归本 runner 独占，避免两套重试叠加扭曲请求计数。`build_http_client` 已分离 connect/read/write/pool 超时（前一波交付，本波直接复用）。

### 1.4 SessionWorker `runtime/session_worker.py`

| 位置 | 说明 |
|---|---|
| `GuardBlockedError(Exception)` | 守护致命拦截承载的结构化错误（`exc.error: AgentError`）。 |
| `__init__` | 新增 `usage_record_provider` / `guard_settings_provider`；每轮 `_run_agent` 重置 `_partial_text/_finalized_turn_ids/_guard/_tool_fingerprints/_guard_repeat_streak/_guard_fatal/_current_api_key/_current_model_config`。 |
| `_build_guard(turn)` | 从注入的 settings provider 取配置（异常回落 `{}`），`GuardConfig.from_settings(settings)` 构造 `ExecutionGuard`。 |
| `_on_tool_call(turn, data)` | 预算闸门先行；guard `before_tool(tool_name, args, side_effect)`。`allowed=False` → `_handle_guard_denied`；否则写真实工具行、预留外部副作用、发 `tool_call`。 |
| `_handle_guard_denied(...)` | 拒绝调用不触达真实外部操作：写一条 `status=denied` 工具行（`result_text=message_zh`），`note_tool_result(fingerprint, progressed=False)`，回喂 `tool_result(outcome="denied", content={"status":"denied","reason":...,"message_zh":...})`。`loop_blocked/step_limit` 或 `repeat_blocked` 连续 2 次 → 致命：`build_catalog_error("ToolExecution", code="guard_<kind>", ...)`（中文标签只来自目录，运行时不手写中文散落），置 `_guard_fatal` 并 `adapter.cancel()`。 |
| `_on_tool_result(...)` | 成功工具后 `note_tool_result(fingerprint, progressed=<success 且输出非空>)`。 |
| `_finalize_error(turn, request, exc)` | 统一失败/中断收尾（见 §2）。 |
| `_finalize_failed(...)` | 薄包装，直接调 `_finalize_error`，兼容既有测试与调用点。 |
| 成功路径 `_run_agent` | 补 `record_usage` 回调（异常只 `emit("error")` 不打断收尾）；`guard.note_turn_progress(True)`。 |

`runtime/manager.py`：构造 `SessionWorker` 时透传 `usage_record_provider` / `guard_settings_provider`。

## 2. 收尾语义与状态映射（契约 §1/§2/§3/§7）

`_finalize_error` 执行顺序：

1. **幂等标记**：`turn.id in _finalized_turn_ids` 直接返回（重复收尾不重复写部分消息 / 错误行）。
2. **取消判定**：`is_cancellation(exc)` → 走既有 `_finalize_cancelled`（行为不变）。
3. **结构化错误**：`RetryExhausted` 取 `last_error`；`GuardBlockedError` 取 `exc.error`；否则 `classify(...)`。
4. **INTERRUPTED vs FAILED**：`partial_text` 非空且（`error.retryable` 或 `category ∈ {Connection, Timeout, RemoteProtocol, IncompleteStream, ServerError}`）→ `INTERRUPTED`；否则 `FAILED`。
5. **先落部分输出**：`partial_text` 非空 → 写一条 assistant 消息（`kind=text`，`metadata={interrupted, partial, turn_status, finish_reason: category, turn_id}`），`emit("message_added")`，再 `emit("assistant_interrupted", ..., text, saved=True)`；同一 turn 只写一次。空输出什么都不写。
6. `repo.turns.finish(turn.id, status, error=<中文摘要>)`。
7. `repo.turn_errors.add(...)`：payload = `error.to_dict()` + `turn_status/partial_text_saved/partial_chars/provider/model/session_id/turn_id`；`emit("turn_error", ..., payload=payload)`。
8. **连接状态**（按类别映射，不再用堆栈子串猜 401）：
   - `Authentication/Authorization`：有 key → `auth_expired`；无 key → `auth_missing`。
   - `Connection/Timeout/RemoteProtocol/IncompleteStream/ServerError` 及其余 → `disconnected`。
9. **会话状态**：`INTERRUPTED` → `IDLE`（可继续聊，新请求非续传）；`FAILED` → `FAILED`（保持现有语义）。
10. **笔记**：`本轮中断/执行失败：<title_zh>。<第一条 suggestion_zh>`；英文堆栈 / chain 只进 `turn_errors.payload` 与错误卡片，不塞笔记。
11. **外部副作用**：仅当本轮确有工具行（`list_by_turn` 非空）才 `mark_turn_uncertain`；重试耗尽但无工具不标 uncertain。
12. `turn_finished` 补可选字段 `status/error_category/request_id/retryable`（旧字段不删）。

| 错误类别 | turn 状态（有部分文本） | turn 状态（无部分文本） | 连接状态 | 可重试 |
|---|---|---|---|---|
| Authentication / Authorization | FAILED | FAILED | 有 key `auth_expired`，无 key `auth_missing` | 否 |
| Connection / Timeout / RemoteProtocol / IncompleteStream / ServerError | INTERRUPTED | FAILED | `disconnected` | 是（策略内） |
| RateLimit / BurstProtection | INTERRUPTED（有部分文本时） | FAILED | `disconnected` | 是（策略内） |
| ToolExecution（守护拦截） | FAILED | FAILED | `disconnected` | 否 |
| Unknown / 其余 | FAILED | FAILED | `disconnected` | 否 |

## 3. 重试硬边界与实测请求计数

边界规则（契约 §4）：自动重试仅在**尚未流出任何 `text_delta`、尚未发生 `tool_call/tool_result`、副作用无 uncertain / 非幂等写入**时进行；适配器侧再叠加 `emitted_output` 判定，一旦本尝试有输出即阻断重试。

端到端实测（本地线程化 OpenAI 兼容 SSE 服务，真实 AppService + Runtime + SQLite + adapter；策略 `attempts=2`，`base_delay_s=0.01`，`jitter=0`；500 场景 `attempts=3`）：

| 场景 | 到达服务器请求数 | `adapter_retry` 事件数 | 最终 turn | 错误类别 | 说明 |
|---|---|---|---|---|---|
| 连接拒绝（端口关闭） | 0（根本没连上） | 1（attempt 1） | FAILED | `Connection` | ConnectError 可重试，策略尝试 `attempts` 次；无部分输出，无 assistant 消息。 |
| 固定 429 + `Retry-After: 0` | 2 | 1（attempt 1） | FAILED | `RateLimit` / `BurstProtection` | 重试耗尽；`retryable=True`。 |
| 前两次 500，第三次正常 SSE | 3 | 2 | COMPLETED | — | 成功后仅一条 assistant 消息，文本无重复（无 `Hello world!Hello world!`）。 |
| 401 | 1 | 0 | FAILED | `Authentication` | 不可重试；`recovery_actions` 含 `reauthenticate`；连接 `auth_expired`；`request_id=req-401-e2e`。 |
| 流式断流（chunked 半包，两段已 flush） | 1 | 0 | INTERRUPTED | `Connection`（incomplete chunked read） | 已有部分文本，禁止重放。 |
| chunked 半包（一段已 flush） | 1 | 0 | INTERRUPTED | `Connection` | 同上。 |
| 工具调用后断流 | runner 重试 0 次（无 `adapter_retry`） | 0 | FAILED（无部分文本） | SDK 包装错误 | 已 emit 工具事件阻断重放；工具行仅一条。注：SDK 模型循环在本地工具结果后会续发一次请求（非 runner 重试），故服务器计数为 2；断言点为无重试事件、工具行一条、外部效果与工具行一致。 |

> 传输层说明：合法 SSE chunk 后直接干净断连，httpx/openai SDK 会按正常 EOF 收尾、不抛异常；只有在 chunked 编码下半帧断开（incomplete chunked read）才会触发 `RemoteProtocolError` → `Connection/IncompleteStream`。中断场景因此统一走 chunked 分块断流构造，这是对真实 SDK 行为的适配，不是 Mock 造假。

## 4. 部分输出落库证据

e2e 中断轮从真实 SQLite 读出的 assistant 消息（经 `service.messages(session.id)`）：

**场景 `partial_stream`**（两段 delta `Hello ` + `partial` 后 chunked 断流）：

- `role` = `assistant`，`kind` = `text`
- `content` = `Hello partial`
- `metadata`：
  ```json
  {
    "interrupted": true,
    "partial": true,
    "turn_status": "interrupted",
    "finish_reason": "Connection",
    "turn_id": "turn_<16hex>"
  }
  ```

**场景 `chunked_half`**（一段 delta `truncated ` 后半帧断开）：

- `content` = `truncated `
- `metadata`：同上结构，`finish_reason="Connection"`，`turn_status="interrupted"`。

**`turn_errors` 记录**（同一轮）：

- 扁平列：`category="Connection"`，`code="sdk_connection"`，`retryable=1`，`request_id` 可为空，`http_status` 为空。
- `payload`：含 `message_raw`、`exception_type`、`chain`（异常链逐行，非空）、`provider/model/session_id/turn_id`，以及收尾上下文 `turn_status="interrupted"`、`partial_text_saved=true`、`partial_chars`、`provider`、`model`。
- 事件：`assistant_interrupted(session_id, turn_id, text, saved=True)` 已发出；`assistant_done` **未**发出。
- 幂等：同一 turn 重复调 `_finalize_error` 两次，assistant 消息数不增（测试 `test_double_finalize_writes_partial_message_once`）。

## 5. 逐条测试结论

新增 e2e 测试（真实本地 HTTP + 真实 SQLite，仅服务器为线程 Mock）：

`tests/test_harness_retry_integration.py`（5）：

| # | 用例 | 结论 |
|---|---|---|
| 1 | `test_connect_refused_failed_no_partial` | PASS：FAILED / `Connection` / `retryable=True`；服务器 0 请求；1 个 `adapter_retry`；`turn_errors` 1 条；无 assistant 消息；`latest_turn_error.turn_id` 匹配。 |
| 2 | `test_rate_limit_retries_then_fails` | PASS：2 请求，1 次重试（attempt 1）；FAILED，类别 `RateLimit`/`BurstProtection`，`retryable=True`。 |
| 3 | `test_500_then_success_single_assistant_message` | PASS：3 请求，2 次重试；COMPLETED；仅一条 assistant 消息，内容 `Hello world!`，无重复文本。 |
| 4 | `test_401_authentication_single_request_auth_expired` | PASS：1 请求；FAILED / `Authentication`；`recovery_actions` 含 `reauthenticate`；连接 `auth_expired`；`request_id=req-401-e2e`。 |
| 5 | `test_success_records_real_usage` | PASS：成功轮后 `harness_budget_summary('session', sid)` 真实 token：`input=10, output=4, requests>=1`；`provider` scope（`openai`）与 `model` scope（`openai:local-model`）均有记录。 |

`tests/test_harness_interrupt.py`（6）：

| # | 用例 | 结论 |
|---|---|---|
| 2 | `test_partial_stream_interrupted_persists_partial` | PASS：INTERRUPTED；一条 assistant 消息，metadata `interrupted/partial/turn_status` 齐全，content 含两段文本；`turn_errors` 有记录且 `chain` 非空；`assistant_interrupted` 收到，`assistant_done` 未发。 |
| 3 | `test_chunked_half_interrupted` | PASS：INTERRUPTED；一条 assistant 消息，`interrupted=true`，content 含已 flush 的半帧文本；错误类别属瞬时集合；`assistant_interrupted` 收到。 |
| 6 | `test_tool_then_close_does_not_replay` | PASS：无 `adapter_retry`；工具行仅一条（只读 `git_status`）；无部分文本 → FAILED；只读工具不预留外部效果行，`external_effects` 与工具行一致（空）；错误记录落库。 |
| 8a | `test_guard_repeat_blocked_records_denied_result` | PASS：`repeat_tool_threshold=2`；`harness_guard_events` 有 `repeat_blocked`；被拒调用落为 `denied` 工具行且 `result_text` 非空；`tool_result(outcome=denied)` 回喂模型，`content.status="denied"`；本轮 FAILED，目录错误 `ToolExecution/guard_repeat_blocked`。 |
| 8b | `test_guard_disabled_passes_through` | PASS：`enabled=False` 整轮放行；无 guard 事件、无 denied 工具行；turn COMPLETED。 |
| 10 | `test_double_finalize_writes_partial_message_once` | PASS：同一 turn 两次 `_finalize_error`，assistant 消息数不增。 |

**全量测试**：`pytest -q` → **325 passed, 1 skipped**（原始输出见 `artifacts/harness/h1/pytest-C.txt`，0 failed）。

## 6. 未做项 / 边界说明

- **未做断点续传**：OpenAI Chat Completions 无续传协议；INTERRUPTED 后只能由用户发起新请求（契约 §1），未实现任何自动续传。
- **未改 `ui/` 与 `utils/redact.py`**：错误卡片四层渲染、脱敏规则扩展属并行 D 波；本波只保证 `turn_errors.payload` 与事件字段按契约提供，中文标签来自 `AgentError` 目录。
- **SDK 内部重试已关闭**（`max_retries=0`）；若后续接入其他 provider SDK，需同样确认其内部重试不与本 runner 叠加。
- **只读工具不建外部效果行**：`external_effects` 仅对 `SIDE_EFFECT_TOOLS` 预留；只读工具（`git_status` 等）失败收尾时不标 uncertain，与既有语义一致。
- **`partial_stream` 干净 EOF 不触发异常**：这是 SDK/HTTP 层真实行为；中断构造统一使用 chunked 半帧断开。
- **预算闸门**：既有 Task 预算（Token / 模型调用 / 工具调用 / 墙钟）与 `_check_mid_turn_budget` 保持不动；本波只补成功路径的用量落库与守护进度记录。
- 并行 D 波在工作树中改动的 `ui/components.py`、`utils/redact.py` 及其测试不属于本波，未在本报告范围内复核。
