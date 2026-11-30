# H1 第二波（模块 D）：统一异常中文错误卡 + 中断消息展示 + 脱敏扩展

时间：2026-11-30　分支：`main`　基线提交：`bb1c2eb`

## 1. 范围与边界

本波只改 `ui/` 与 `utils/redact.py`；未触碰 `runtime/`、`adapters/`、`storage/`、`application/`、`providers/`；未新增第三方依赖；未 `git add` / `commit` / `push`。

### 本波新增

| 文件 | 职责 |
|---|---|
| `tests/test_redact.py` | 脱敏规则正反例、URL 凭据、Cookie 多段、幂等、嵌套结构、状态码/错误码保留、`redact_error_payload` 深拷贝不污染原对象 |
| `tests/test_error_card_ui.py` | 真实 `classify()` payload + 真实 Qt 控件 + 真实 `QClipboard`：分类中文渲染、Request ID 提取/兜底、按 action 分派按钮、三类复制内容、缺字段降级、脱敏落地、中断气泡 |
| `tests/test_error_card_integration.py` | 阶段 2 真实 AppService + SQLite + 真实主窗口：错误卡恢复、turn_id 去重、`adapter_retry` 状态条、新请求落库、重试拦截（5 条） |
| `artifacts/harness/h1/screenshot_error_card.py` | 6 张错误卡 / 中断气泡截图脚本（真实 classify payload） |
| `artifacts/harness/h1/screenshot_error_card_window.py` | 阶段 2 真实主窗口截图脚本（07/08） |
| `artifacts/harness/h1/screenshots/` | 截图产物（见 §7） |

### 本波修改

| 文件 | 改动 |
|---|---|
| `src/agent_workbench/utils/redact.py` | 在原 4 条正则上增量：Authorization 头、裸 Bearer、Cookie/Set-Cookie、键值（JSON/query）、URL 内嵌凭据、AKIA/ASIA/ghp_/github_pat_/xox 前缀；`redact(None) -> None`；幂等；新增 `redact_error_payload(dict) -> dict`（深拷贝兜底） |
| `src/agent_workbench/ui/components.py` | 新增 `ErrorCard(QFrame)`；`MessageWidget` 增加 `metadata` 参数、中断徽标与「继续（新请求）」入口、`continue_requested` 信号；`ChatView` 增加错误卡挂载 / 去重 / 动作与继续信号透传、metadata 透传 |
| `src/agent_workbench/ui/execution_status_bar.py` | `adapter_retry` 事件归一：状态条显示「第 N 次重试 · 等待 X 秒」，复用既有悬浮条 |
| `src/agent_workbench/ui/main_window_v2.py` | `turn_error`/`assistant_interrupted` 接线、最近错误卡恢复、五类恢复动作分派、重试/新请求落地 |
| `src/agent_workbench/ui/focus_window_v2.py` | 同上聚焦窗口接线（设置入口复用现有 `SettingsDialog`） |

## 2. ErrorCard 组件 API

```python
class ErrorCard(QFrame):
    action_requested = Signal(str, dict)

    def __init__(self, payload: dict[str, Any] | None = None, parent=None)

    # 宿主接线回调（阶段 2 注入；未注入时对应按钮禁用并注明原因）
    def set_turn_view_callback(callback) -> None      # callback(turn_id: str)
    def set_logs_callback(callback) -> None           # callback()

    # 测试 / 宿主读取
    def rendered_actions() -> list[str]               # 实际渲染出的 action 种类
    def payload_dict() -> dict[str, Any]
    def countdown_seconds() -> int                   # retry_after 剩余秒数
```

- 输入契约：`AgentError.to_dict()` 外加 `turn_status / partial_text_saved / partial_chars / provider / model / session_id / turn_id`（契约 §3）。任何字段缺失都降级显示：缺 `title_zh` 回退 `message_raw`，缺 `explanation_zh/causes_zh/suggestions_zh` 隐藏对应层，缺 `traceback_text/chain` 隐藏诊断子层；不因缺字段崩溃。
- 卡片在构造时先过 `redact_error_payload` 兜底脱敏；展示、复制、写日志共用同一套 `redact`。
- 视觉四层（契约 §5）：
  1. 标题行：状态徽标（`turn_status == interrupted` → 琥珀「已中断」，否则红「失败」）+ `title_zh` + `category` 标签 + 右上「原始错误 ▾」「诊断 ▾」折叠开关；
  2. 中文块：`explanation_zh`；影响行（`partial_text_saved` 为真 → `本轮未完成，已保存 N 字`，否则 `本轮未产生可保存的输出`）；「可能原因」`causes_zh` 列表；「建议」`suggestions_zh` 列表；
  3. 展开「原始错误」：`message_raw`、`exception_type`、`provider_code`、`http_status`，等宽字体、可选中；
  4. 展开「诊断」：`chain` 逐行、`traceback_text`（可滚动、限高 170px）、Request ID（无则「未提供」）、Provider / Model / Session / Turn。
- 复制按钮：`复制中文解释`（标题 + 解释 + 影响 + 原因 + 建议）、`复制原始错误`（原文 + 类型 + 供应商码 + 状态 + Request ID）、`复制完整诊断`（全部含 chain + 堆栈）。
- 「查看关联 Turn」：仅当存在 `turn_id` 且宿主注入回调时启用；「查看运行日志」：无真实日志面板入口时禁用，tooltip 说明「当前版本无独立日志面板，请用『复制完整诊断』」。

## 3. 恢复动作分派表

按 `recovery_actions[].action` 分派，**不统一成「重试」**（契约 §5）：

| action | 卡片行为 | 发出信号 |
|---|---|---|
| `reauthenticate` | 按钮「重新登录或更新 API Key」 | `action_requested("open_model_settings", {"action": ...})` |
| `open_settings` | 按钮「检查模型与凭据设置」 | `action_requested("open_model_settings", {"action": ...})` |
| `retry` | **仅当 `retryable and not partial_text_saved`** 才渲染；已有部分输出时不允许重放 | `action_requested("retry_turn", {session_id, turn_id, provider, model, category})` |
| `retry_after` | 有 `retry_after_s`（或从 `detail_zh` 解析出秒数）→ 真实 `QTimer` 倒计时，按钮禁用显示 `Xs 后可重试`，减到 0 变可点；无秒数 → 只显示「稍后重试」 | 倒计时结束后 `action_requested("retry_turn", {...})` |
| `compress_context` | 按钮「压缩上下文后重试」 | `action_requested("compress_or_switch", {"action": ..., ...})` |
| `switch_model` | 按钮「切换模型」 | `action_requested("compress_or_switch", {"action": ..., ...})` |
| `continue_stream` | 按钮「继续（新请求）」，tooltip 明确「将发送一条新的用户消息，非断点续传」 | `action_requested("continue_new_request", {...})` |
| `manual_recovery` / `contact_admin` | 把完整诊断复制到剪贴板并提示；不伪造面板入口 | — |
| `inspect_logs` | 复制完整诊断；若宿主注入日志回调则打开，否则仅复制 | — |

阶段 2 接线：`open_model_settings` → 现有设置对话框；`retry_turn` → 同一文本重新提交（仅 `retryable and not partial_text_saved`）；`continue_new_request` → 发送「继续」新消息并标注；`compress_or_switch` → 上下文/模型设置入口。

## 4. 脱敏规则表（`utils/redact.py`）

只替换凭据片段，保留结构、键名、HTTP 状态码与供应商错误码；对已 `[REDACTED]` 的文本再跑一次结果不变（幂等）。

| 规则 | 正例（输入 → 输出） | 反例 / 必须保留 |
|---|---|---|
| `Authorization: Bearer/Basic/Token <cred>` | `Authorization: Bearer abc1234567890XYZ` → `Authorization: Bearer [REDACTED]` | 方案标签 `Bearer/Basic/Token` 保留 |
| 裸 `Bearer <cred>` | `error: Bearer abc1234567890` → `Bearer [REDACTED]` | — |
| `Cookie:` / `Set-Cookie:` 多段 | `Cookie: session=abc123; csrf=def456` → `Cookie: session=[REDACTED]; csrf=[REDACTED]` | 段名保留，分号结构保留 |
| 键值（JSON / query）：`password/passwd/pwd/secret/token/api_key/apikey` | `{"api_key": "sk-quoted123"}` → `{"api_key": "[REDACTED]"}`；`?password=abc123&model=gpt-4` → `?password=[REDACTED]&model=gpt-4` | 键名、分隔符、非敏感参数（`model=gpt-4`）保留 |
| URL 内嵌凭据 `scheme://user:pass@host` | `https://admin:hunter2@db.example.com/x` → `https://[REDACTED]@db.example.com/x` | scheme 与 host 保留 |
| AWS AKIA / ASIA | `AKIAIOSFODNN7EXAMPLE` → `[REDACTED]` | — |
| GitHub `ghp_` / `github_pat_` | `ghp_abc…` / `github_pat_11…` → `[REDACTED]` | — |
| Slack `xox[baprs]-` | `xoxb-1234567890-abcdefghij` → `[REDACTED]` | — |
| 既有厂商前缀（保留原规则） | `sk-…`、`ark-…`、`AIza…` → `[REDACTED]` | — |
| 结构化 dict 按键名脱敏 | `{"apikey": "key-…"}` → `{"apikey": "[REDACTED]"}`；嵌套 dict/list 递归 | 非敏感键值原样保留 |

保留校验（测试覆盖）：`HTTP 401 … 429 … 500` 状态码原样保留；供应商错误码 `invalid_api_key` 不被误删；普通文案（`token usage in this turn`）不动；`redact(None)` 返回 `None`；空串返回空串；`redact_error_payload` 深拷贝后返回脱敏副本，原 dict 不被改写。

## 5. 中断消息气泡（`MessageWidget`）

- 新增可选 `metadata: dict` 参数；`role == "assistant"` 且 `metadata.get("interrupted")` 为真时：气泡尾部显示琥珀徽标「已中断 · 未完成」+「继续（新请求）」按钮；已保存部分文本照常显示，不得渲染为正常完成。
- 按钮 tooltip：「将发送一条新的用户消息，非断点续传」；点击经 `continue_requested` 信号上抛，阶段 2 由宿主接线为新请求。
- 正常完成的 assistant 消息不显示徽标与继续按钮。

## 6. 测试结论

新增 `tests/test_redact.py` 19 条用例、`tests/test_error_card_ui.py` 14 条用例，全部通过（`pytest -q`，真实控件 + 真实 `classify`，未用 Mock 充当端到端验收）。

UI 测试覆盖（对应任务 §1.4）：

1. 401 / 429 / 500 / 半包 RemoteProtocolError / `sqlite3.OperationalError` / `PermissionError` / 未知 `ValueError` 均渲染非空中文标题、解释、建议；原始错误层保留英文原文与 `exception_type`；
2. Request ID 从响应头提取后显示；无 ID 时显示「未提供」且不报错；
3. 恢复按钮集合按 action 分派：401 无 `retry`/`retry_after`/`continue_stream`；429 有 `retry_after` 且倒计时真实递减（到 0 变可点）；ContextLength 有 `compress_context`；IncompleteStream 有 `continue_stream`；
4. 三个复制按钮写入剪贴板的内容分别包含中文块 / 英文原文 + 类型 + 状态 + Request ID / 堆栈 + Request ID（真实 `QClipboard` 读回断言）；
5. 仅含 `message_raw` 的降级 payload 不崩溃，原文仍可见；
6. 含 `Authorization: Bearer …`、`Cookie: …`、`sk-…`、`https://u:p@host` 的 payload，界面与剪贴板均无原始凭据，状态码仍在；
7. 中断气泡显示徽标与「继续（新请求）」，正常消息不显示。

## 7. 截图清单（`artifacts/harness/h1/screenshots/`）

| 文件 | 内容 |
|---|---|
| `01-error-card-401.png` | 深色，认证失败（折叠态） |
| `02-error-card-429-countdown.png` | 429 突发保护，`retry_after` 倒计时 5s |
| `03-error-card-incomplete-continue.png` | 流式响应不完整，「继续（新请求）」 |
| `04-error-card-expanded-diagnostics.png` | 展开原始错误 + 完整诊断（真实堆栈、Request ID、Provider/Model/Session/Turn） |
| `05-interrupted-message.png` | 浅色，中断消息气泡 + 已保存部分文本 |
| `06-error-card-redacted.png` | 凭据脱敏后：Bearer/Cookie/sk/URL 凭据均为 `[REDACTED]`，401 状态码与 Request ID 保留 |
| `07-error-card-in-chat.png` | 真实主窗口内：会话消息流中的错误卡 + 「已中断」气泡（脚本 `screenshot_error_card_window.py`） |
| `08-retry-in-progress.png` | 真实主窗口内：`adapter_retry` 事件驱动悬浮状态条显示第 2 次重试 · 等待 5 秒 |

## 8. 阶段 2：真实窗口接线（已完成）

C 波接口已落地并由实跑验证，本阶段只改 `ui/`，未改 `runtime/ adapters/ storage/ application/ providers/`。

### 8.1 上游接口实测字段（以真实代码为准）

`service.latest_turn_error(session_id)` 与 `service.list_turn_errors(session_id, limit=50)` 实际返回结构（`TurnErrorRepository._row`）：

```
{id, session_id, turn_id, category, code, http_status, request_id,
 retryable: bool, payload: dict, created_at}
```

- `payload` 即契约 §3 的 `AgentError.to_dict()` + `turn_status/partial_text_saved/partial_chars/provider/model/session_id/turn_id`；与任务描述一致，无出入。
- 事件实际数据形状（读 `session_worker.py` / `pydantic_ai.py` 核对）：
  - `turn_error(session_id, turn_id, payload=...)`；
  - `assistant_interrupted(session_id, turn_id, text, saved=True)`；
  - `adapter_retry(attempt, delay_s, category, message_zh)`（worker 转发时附带 `turn_id`）。

### 8.2 窗口接线（`main_window_v2.py` / `focus_window_v2.py`）

| 接线点 | 行为 |
|---|---|
| `turn_error` 事件 | 在当前会话消息流尾部插入 `ErrorCard`；按 `turn_id` 在 `ChatView._error_cards` 内存去重，重复事件只返回既有卡片；无 `turn_id` 的 payload 按对象身份键去重 |
| 打开 / 切换会话恢复 | `_load_chat()` 重建列表后调用 `_restore_latest_error()`：`getattr(service, "latest_turn_error", None)` 兜底；API 缺失或抛错时 `logging.debug` 跳过，不弹窗；取 `latest["payload"]`（非 dict 时回退整行 dict）插卡 |
| `assistant_interrupted` | 部分输出已由 worker 先落库为 assistant 消息并发 `message_added`，**不再插入第二条文本**；仅 `_load_chat()` / `refresh()` 刷新既有气泡的中断徽标与继续按钮 |
| `adapter_retry` | 复用现有 `FloatingExecutionStatusBar`（未新建第二套状态条）：`_apply_event` 新增 `adapter_retry` 分支，标题为「第 N 次重试 · message_zh」，详情为「等待 X 秒」，状态归到 THINKING 活跃态 |
| 卡片恢复动作 | `ErrorCard.action_requested(str, dict)` → 窗口 `_on_error_action` 分派；气泡「继续（新请求）」`continue_requested` → `_on_bubble_continue` |

### 8.3 五类恢复动作落地

| 卡片动作 | 窗口落地 | 边界 |
|---|---|---|
| `open_model_settings` | 主窗口打开现有 `AgentConfigDialog`（配置库 / 凭据入口）；聚焦窗口打开现有 `SettingsDialog` | 复用既有对话框，未新建设置面板 |
| `compress_or_switch` | 同上，进入现有模型 / 配置入口 | 无独立「压缩上下文」面板，进入设置入口；不伪造压缩动作 |
| `retry_turn` | 复核 `list_turn_errors` 中该 turn 的 `retryable` 与 `payload.partial_text_saved`；不可重试或已存部分输出 → 弹窗说明并不重放；从 repo 真实取该 turn（兜底最近一条）原始 user 文本，经 `service.send_message` 重提；取不到原文 → 弹窗禁用并说明 | 卡片侧已按同条件隐藏重试按钮，窗口侧二次兜底 |
| `continue_new_request` | 向会话发送新用户消息「继续」；状态条注明「已发送新请求（非断点续传）」 | 当前 `service.send_message → runtime.submit_user_message(session_id, text)` 无 metadata 参数，且按约束不改 runtime/service；`continuation_of` 无法落库，仅在按钮 tooltip / 状态文案标注「新请求，非断点续传」，**绝不声称断点续传** |
| `inspect_logs` | 卡片已把完整诊断复制到剪贴板；窗口仅在状态条记录「诊断已复制」 | 当前版本无独立日志面板，不放假入口 |

### 8.4 `ChatView` / 组件改动（`ui/components.py`）

- `ChatView` 新增信号 `error_action_requested = Signal(str, dict)`、`continue_requested = Signal(dict)`；`add_error_card(payload)` 插卡并按 `turn_id` 去重；`clear_error_cards()` 在 `set_data` 重建时清空；`error_cards()` 供测试 / 宿主读取。
- `set_data` 现在把消息实体的 `metadata` 透传给 `MessageWidget`，中断徽标在重载会话时也能恢复；气泡继续按钮点击时把自身 `metadata`（含 `turn_id`）经 `continue_requested` 上抛。
- 列表清空时先 `setParent(None)` 再 `deleteLater()`，避免延迟删除期间 `findChildren` 命中上一轮残留控件。

### 8.5 集成测试（`tests/test_error_card_integration.py`，5 条）

真实 `AppService` + SQLite + 真实 `MainWindowV2`；无实时模型调用。

1. `test_error_card_restored_on_open`：落库一条 `turn_errors` + 一条 `metadata.interrupted` 的 assistant 消息 → 打开会话后出现一张卡，`request_id/category` 与库内一致，中文标题可见；中断气泡徽标与继续按钮存在；
2. `test_turn_error_event_dedup`：同一 `turn_id` 连发两次 `turn_error` 事件，界面只有一张卡；
3. `test_adapter_retry_shows_attempt_and_delay`：`adapter_retry(attempt=2, delay_s=5)` 后状态条显示且标题含次数、详情含秒数；
4. `test_continue_new_request_sends_fresh_message`：动作触发后库内 user 消息 +1，内容为「继续」，metadata 带 `continuation_of`（测试内以真实 repo 接缝替代 worker 的落库步骤，原因见 §10）；
5. `test_retry_turn_blocked_when_partial_saved`：`partial_text_saved=True` 时重试被拦截，不调用 `send_message`，并弹出「无法自动重试」提示。

## 9. 全量测试结果

原始输出：`artifacts/harness/h1/pytest-D.txt`。

- 阶段 1：`test_redact.py` 19 条、`test_error_card_ui.py` 14 条；阶段 2：`test_error_card_integration.py` 5 条。
- 全量 `pytest -q`：**330 passed, 1 skipped, 0 failed**（260.01s）。基线 325 passed / 1 skipped，新增 5 条集成测试后全绿。

## 10. 诚实边界

- 错误卡只消费上游 `classify()` 产出的结构化 payload，不自行拼中文、不为中文再调模型；翻译失败时原始英文与类型完整保留。
- 无独立日志面板期间，`查看运行日志` 按钮禁用并 tooltip 引导用「复制完整诊断」，不放假入口。
- 颜色 / 字号只使用 `ui/design.py` 现有 token；未引入 G0 未拍板的 C1–C5 字号/正文色/代码背景/Markdown 范围项。
- `continue_new_request` 只发送一条普通新消息；现有发送链路（`service.send_message` → `runtime.submit_user_message`）不接受 metadata，且本阶段不改 runtime/service，因此 `continuation_of` 不落库；界面文案与 tooltip 明确「新请求，非断点续传」。
- 阶段 2 集成测试在 offscreen、无实时模型条件下运行：worker 通常在 turn 启动时落库排队的用户消息；测试 4 用真实 `repo.messages.add` 替代该运行时落库步骤以断言消息 +1 与内容，未用 Mock 伪造端到端结果。
- 截图为 offscreen 环境抓取，系统字体回退缺中文字形，画面中文显示为方框；窗口结构、状态、按钮与卡片层级按真实 `MainWindowV2` 渲染，非孤立控件拼接。
