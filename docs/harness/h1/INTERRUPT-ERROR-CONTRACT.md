# H1 契约：中断语义、错误对象与错误卡片

> 冻结版本：H1-c1（2026-11-30）。C（运行时/适配器）与 D（界面）两侧都按本文实现，**任一侧不得单方面改字段名**。

## 1. Turn 状态语义（`domain/enums.py::TurnStatus`，枚举已存在）

| 状态 | 触发条件 | 历史是否保留 | 可否自动重试 |
|---|---|---|---|
| `COMPLETED` | 拿到最终输出并落库 | 完整 assistant 消息 | — |
| `INTERRUPTED` | 流式输出过程中连接中断 / 半包 / 重试耗尽 / 模型侧提前结束，**且已有部分输出**；或发生瞬时错误但**已经产生增量文本或工具事件**（不允许重放） | **已收到的部分文本必须落库**，标 `interrupted` | 只能由用户点「继续」发起**新请求** |
| `FAILED` | 确定性硬错误：认证/授权/模型不存在/上下文超限/内容过滤/守护拦截/进程崩溃/数据库错误 | 若有部分文本仍要落库（同 INTERRUPTED 规则） | 否，按恢复动作走 |
| `CANCELLED` | 用户停止 / 预算暂停（现有语义不变） | 现有 `_finalize_cancelled` 行为不变 | — |

判定顺序（C 侧实现，必须遵守）：
1. `is_cancellation(exc)` → CANCELLED（走现有 `_finalize_cancelled`）。
2. `error.retryable` 且 **无部分输出且无工具事件** → 允许 `run_with_retry` 自动重试；耗尽后若有部分输出 → INTERRUPTED，否则 FAILED。
3. `error.retryable` 但 **已有部分输出或已有工具事件** → **禁止自动重试**：有部分输出 → INTERRUPTED；无部分输出但有工具事件 → FAILED（附人工恢复入口）。
4. 非可重试错误 → FAILED。

## 2. 部分输出落库（修复现有缺陷）

- 触发点：`SessionWorker._run_agent` 的失败/中断收尾路径。
- 落库规则：若 `assistant_text` 非空，**必须**先写一条消息：
  - `role=assistant`、`kind=text`、`content="".join(assistant_text)`
  - `metadata={"interrupted": true, "partial": true, "turn_status": "interrupted"|"failed", "finish_reason": "<category>", "turn_id": "<id>"}`
  - 然后 `emit("message_added", ...)`。
- 禁止把部分输出伪装成完成：**不得**再 emit `assistant_done` 携带该文本；改为
  `emit("assistant_interrupted", session_id, turn_id=..., text=..., saved=True)`。
- 幂等：同一 turn 只写一次部分消息（worker 侧用 turn id 标记，重复收尾不得重复写）。
- 空输出时什么都不写，不造假。

## 3. 错误对象与持久化

- 统一对象：`providers/errors.py::AgentError`（字段见 A 报告 §4），**唯一来源**；UI 不得自行拼中文。
- 新表（Migration 12，C 负责）：
  ```sql
  turn_errors(id TEXT PK, session_id TEXT, turn_id TEXT, category TEXT, code TEXT,
              http_status INTEGER, request_id TEXT, retryable INTEGER,
              payload_json TEXT, created_at TEXT)
  ```
  索引 `(session_id, created_at)`、`(turn_id)`。
- 仓储：`repo.turn_errors.add(session_id, turn_id, error_dict)` / `list_by_turn(turn_id)` / `latest_for_session(session_id)` / `list_recent(limit=200)`。
  写入前 `payload_json` 必须已过 `redact`（`AgentError.to_dict()` 已做，仓储再兜一次）。
- 事件：`emit("turn_error", session_id, turn_id=..., payload=<dict>)`，payload = `AgentError.to_dict()` **加上**：
  ```json
  {"turn_status": "interrupted|failed", "partial_text_saved": true, "partial_chars": 123,
   "provider": "...", "model": "...", "session_id": "...", "turn_id": "..."}
  ```
- `turn_finished` 事件增加可选字段：`status`（含 `interrupted`）、`error_category`、`request_id`、`retryable`。既有消费方只读 `status`，不得破坏。

## 4. 重试的硬边界（防重复输出/重复副作用）

自动重试**仅允许**在：尚未收到任何 `text_delta`、尚未发生任何 `tool_call`/`tool_result`、且 `side_effects` 无 `uncertain`/非幂等写入时进行。
其余情况一律不重试，按 §1 收尾。
- 适配器 `_run_inner` 每次尝试前 `await limiter.acquire()`；`ProviderLimiters.for_key(config.provider, config.base_url, config.params)`。
- `RetryPolicy.from_params(config.params)`；`params["retry"]` 支持 `attempts/base_delay_s/max_delay_s/jitter_ratio/respect_retry_after/cap_total_s`。
- 重试过程必须发事件 `emit("adapter_retry", attempt=..., delay_s=..., category=..., message_zh=...)`，UI 显示「第 N 次重试，等待 X 秒」。

## 5. 界面契约（D 侧）

- **错误卡四层**：
  1. 中文标题 + 状态徽标（失败/已中断）+ 分类标签；
  2. 中文解释 + 影响范围（例如「本轮未完成；已生成的 812 字已保存」）+ 建议措施（来自 `suggestions_zh`）；
  3. 展开区「原始错误」：`message_raw` + `exception_type` + `provider_code` + `http_status`；
  4. 展开区「完整诊断」：`chain` 逐行、`traceback_text`、Request ID、Provider / Model / Session / Turn。
- **按钮**：`复制中文解释`、`复制原始错误`、`复制完整诊断`；`查看关联 Turn`、`查看运行日志`（有真实入口才显示，没有就禁用并注明原因）。
- **恢复动作按 `recovery_actions[].action` 渲染，不得统一成「重试」**：
  - `reauthenticate`/`open_settings` → 打开模型设置；
  - `retry` → 仅当 `retryable && partial_text_saved==false` 时显示「重试本轮」；
  - `retry_after` → 显示倒计时（秒数来自 `detail_zh` 或 `retry_after_s`，没有就不显示倒计时）；
  - `compress_context` → 「压缩上下文后重试」/「切换模型」；
  - `continue_stream` → 「继续（新请求）」：发送一条新的用户消息「继续」，并在气泡上注明「新请求，非断点续传」；
  - `manual_recovery`/`contact_admin`/`inspect_logs` → 打开对应面板或复制信息。
- **部分输出消息**：在 assistant 气泡尾部显示「已中断 · 未完成」徽标 + 「继续（新请求）」按钮；不得显示为正常完成。
- 颜色/字号只使用 `ui/design.py` 现有 token，**不引入 G0 未拍板的 C1–C5 项**。

## 6. 脱敏（D 侧统一做）

扩 `utils/redact.py`（在现有 4 条基础上增量，不删除已有规则）：
- `Authorization: Bearer/Basic/Token <cred>`、裸 `Bearer <cred>`；
- `Cookie:` / `Set-Cookie:` 整段值；
- `password/passwd/pwd/secret/token/api_key/apikey` 键值（含 JSON 与 query string 形态）；
- URL 内嵌凭据 `scheme://user:pass@host`；
- 云厂商 key：`sk-`、`ark-`、`AIza`、`AKIA[0-9A-Z]{16}`、`ASIA[0-9A-Z]{16}`、`ghp_`、`github_pat_`、`xox[baprs]-`；
- 错误卡片、日志、数据库写入三处都走同一个 `redact`/`redact_obj`。
禁止为了脱敏丢掉错误分类信息（只替换凭据片段，保留结构与状态码）。

## 7. 预算与守护接线（C 侧）

- 每轮结束（无论成功/中断/失败）在拿到 usage 后调用 `UsageAggregationService.record_usage(...)`，按 `session/provider/model` 写；无 usage 就不写（不造 0 值假记录，除非 usage 真实存在但字段缺失）。
- 守卫：每轮创建 `ExecutionGuard`；工具调用前 `before_tool`，返回 `allowed=False` 时把拒绝作为工具结果回给模型（`outcome=denied`，附 `message_zh`）；`repeat_blocked` 连续 2 次或 `loop_blocked`/`step_limit` → 本轮以 `FAILED` 收尾，`category=ToolExecution`、`code=guard_<kind>`。
- `harness_guard_settings()` 的 `enabled=False` 必须能整轮放行（回滚开关）。
