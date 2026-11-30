# FloatingExecutionStatusBar · 设计与状态映射（G0 阶段冻结）

> 组件：`FloatingExecutionStatusBar(QWidget)`，主工作台与 FocusWindow 共用同一类。
> 边界：**只做运行状态 UI**；不改 Runtime / SessionWorker / Adapter / 数据库 / 消息持久化；不新建第二套停止或会话状态机。
> 基线：commit `2ae8622` 之后的工作树；`pytest -q` 基线 **115 passed**（证据 `artifacts/acceptance/ui-v3-chat/G0-r2/pytest-baseline.txt`）。

## 1. 目标与非目标

| | 内容 |
|---|---|
| 目标 | 在消息区与 Composer 之间提供一条固定浅色悬浮状态条，把当前会话的真实执行过程（思考 / 生成 / 工具 / 停止 / 完成 / 失败 / 中断）以低干扰方式呈现；点击打开现有运行详情入口 |
| 复用 | 事件订阅沿用两窗口现有 `bridge.event_received` 连接；停止态复用 `UiBridge._stopping` / `is_stopping` / `stop_state_changed`；详情入口复用现有 Inspector |
| 非目标 | 不在状态条上做停止/暂停操作；不新增总线事件；不改 Adapter 执行逻辑；不做百分比进度；不做第二套会话状态缓存以外的持久化 |

## 2. 组件结构

```
FloatingExecutionStatusBar(QWidget)
├── 状态缓存：_states: dict[session_id, BarState]（仅内存，随会话生命周期）
├── 当前绑定：_session_id: str | None
├── 信号：open_details_requested = Signal(str)   # 携带 session_id；点击触发，不做停止
├── 输入：feed(event: RuntimeEvent)              # 由窗口 _on_event 转发，不自行订阅总线
├── 输入：set_session(session: Session | None)  # 切会话时刷新并恢复缓存态
└── 内部：状态图标 / Agent 名 + 动作主标题 / 辅助描述 / 状态徽标 / Tooltip
```

- 状态条**参与正常布局**（插入 ChatView 与 Composer 之间），非绝对定位覆盖；IDLE 时隐藏并释放布局空间。
- 每个窗口实例化一个；不随切会话重复创建、不重复订阅。

## 3. RuntimeEvent → UI 状态映射表

> 会话隔离：所有事件先按 `event.session_id` 过滤；后台会话事件仍写入 `_states` 缓存但不渲染当前条。派生链均标注依据；**无真实来源的状态一律不进入 UI**。

| UI 状态 | 来源事件 / 字段 | 派生依据 | 覆盖路径与限制 |
|---|---|---|---|
| `IDLE`（隐藏） | 无活动 turn；`session_status ∈ {idle, ended}`；`turn_finished` 完成态超时后 | 无活动即不显示 | — |
| `THINKING` | `turn_started(turn_id)`；其后未收到 `assistant_delta`；`session_status ∈ {queued, running}` | `turn_started` 置 THINKING；首个 `assistant_delta` 转 GENERATING | **web_agent / web_playwright 无 `text_delta`**：该路径全程停留 THINKING 直到 `turn_finished`，属已知限制 |
| `GENERATING` | `assistant_delta(text, turn_id)` ≥ 1 次 | 首个 delta 触发迁移；后续 delta 保持 | 仅 `pydantic_ai`（`adapters/pydantic_ai.py:85`）与 `codex_native`（`adapters/codex_native.py:434`）发 delta |
| `TOOL_RUNNING` | `tool_call(tool_call: {tool_name, args, status, duration_ms, call_id})`；未收到配对 `tool_result` | 按 `call_id` 配对；`tool_result` 回到上一态（THINKING/GENERATING） | `web_agent` 直接连发 `tool_call`+`tool_result`，工具态停留极短，属路径特性 |
| `WAITING_APPROVAL` | **无真实来源（本轮不进入）** | `codex_approval(kind, decision, summary)` 是**决策结果通知**（accept/decline/granted/auto_answer），不是阻塞等待态；`pydantic_ai`/`web_agent`/`web_playwright` 均不发 approval；`SessionStatus.PAUSED` 仅来自预算暂停与协作暂停，与审批无关 | 见 §7 已知限制；UI 不得伪造"等待授权" |
| `STOPPING` | `UiBridge.is_stopping(sid)`；`bridge.stop_state_changed(sid)` | 复用 `_stopping` 集合，不新建停止态；`turn_finished` 或 `session_status ∈ {idle, failed, paused, ended}` 由 bridge 清除（`bridge.py:39–48`） | 收到取消请求 ≠ 已停止；停止中持续显示直到 Runtime 确认终止 |
| `COMPLETED` | `turn_finished(status=completed)` | 显示约 2.5s 后隐藏 | — |
| `FAILED` | `turn_finished(status=failed, error=...)` | 保留到用户关闭或新任务；错误取首行简述（Runtime 已 redact），不渲染堆栈 | — |
| `INTERRUPTED` | `turn_finished(status=interrupted)` | **当前无 emitter**：枚举存在（`enums.py:21`），worker 未发出该状态；保留预留 | `cancelled`（用户停止 / 预算暂停）**不映射** INTERRUPTED：用户停止→停止确认后隐藏；预算暂停→`PAUSED_AUX` |
| `PAUSED_AUX`（辅助徽标，非主状态） | `session_status=paused`（预算上限 / 协作暂停） | 作为辅助提示叠加在当前态徽标上 | 预算暂停见 `session_worker.py:297, 715` |

### 3.1 事件字段速查（worker 实际发射点）

| kind | 关键字段 | 发射点（session_worker.py） |
|---|---|---|
| `turn_started` | `turn_id, trigger, collaboration_id, chain_depth, trace_id` | L343 |
| `assistant_delta` | `text, turn_id` | L445 |
| `assistant_done` | `turn_id, text` | L498 |
| `turn_finished` | `turn_id, status, error?, usage, collaboration_id` | L499 / L716 / L730 / L757 |
| `session_status` | `status, collaboration_id` | `_set_status` L799 |
| `tool_call` | `tool_call{call_id, tool_name, args, status, duration_ms, exit_code}` | L592 |
| `tool_result` | 同上，含 stdout/stderr/error | L641 |
| `codex_approval` | `kind, decision, summary` | L671 |
| `error` | `message`（已 redact） | L236 / L409 / L456 / L489 / L496 / L587 |
| `session_connection` | `state` | L791 |

### 3.2 Agent 名解析（优先级递减）

1. `session.agent_snapshot["name"]`（AgentProfile 快照名，`entities.py:67–80`）；
2. `session.name`；
3. adapter 路由显示名：`pydantic_ai → API Agent`、`web_playwright → Web Agent`、`codex → Codex Agent`、`a2a → A2A Agent`。

## 4. 显隐与定时器规则

| 场景 | 行为 |
|---|---|
| 运行中（THINKING/GENERATING/TOOL_RUNNING/STOPPING/WAITING 预留） | 持续显示 |
| 空闲 | 隐藏，释放布局空间 |
| `COMPLETED` | 显示约 2.5s 后自动隐藏（单次 `QTimer`，可被新事件取消） |
| `FAILED` | 保留到窗口关闭或新 turn 开始 |
| `WAITING_APPROVAL` | 本轮不出现；如后续接入真实等待事件再启用 |
| `STOPPING` | 持续到 Runtime 确认终止（bridge 清除 `_stopping` 后按终态收敛） |
| 切会话 | 立即按目标会话缓存态刷新；目标会话无缓存则按其 `session.status` 归一 |

## 5. 多会话隔离

- `_states` 按 `session_id` 保存最近一次归一化状态（含主状态、动作标题、辅助描述、工具摘要、时间戳）；
- 事件到达先写缓存，再判断是否属于当前会话决定渲染；A 会话事件不落 B 条；
- 后台会话继续跑、缓存持续更新；切回时从缓存恢复真实状态，不依赖"最后一次可见事件"；
- 切会话不产生新的总线订阅；窗口级订阅在 `__init__` 建立一次，FocusWindow 关闭时 disconnect（沿用现有 `closeEvent`）。

## 6. 视觉规格（固定浅色悬浮卡，不随工作台深色主题变化）

| 项 | 值 |
|---|---|
| 背景 | `#FFFFFF` |
| 主文字 | `#202124` |
| 辅助文字 | `#777777` |
| 边框 | `#E8EAED` |
| 阴影 | 低强度柔和阴影（1 级 elevation），无大面积荧光 / 霓虹渐变 / 强发光 |
| 成功 | `#679900`；运行图标底 `#EDF4E2` |
| 错误 | `#D93025` |
| 等待授权（预留） | `#D97706` |
| 总高 | 56–64px |
| 最大宽 | 跟随 Composer 宽度（主窗口 920 / Focus 820）；最小宽 320 |
| 圆角 | 10–12px |
| 水平内边距 | 12–16px |
| 图标 | 18–20px |
| 主标题 | 13–14px |
| 辅助描述 | 11–12px |
| Agent 名 | 12–13px |
| 状态徽标 | 10–11px |
| 布局顺序 | 状态图标 → Agent 名 + 当前动作 → 辅助描述 → 状态徽标；超长省略号，完整内容走 Tooltip |

兼容 Win11 100/125/150/200% DPI；尺寸为 100% DPI 逻辑像素，跟随 Qt 高 DPI 缩放。

## 7. 已知限制（不得在 UI 上绕过）

1. **WAITING_APPROVAL 无真实事件来源**：现有 `codex_approval` 是结果通知；三条路径中仅 codex_native 产生审批事件。本轮状态条不渲染等待授权态。最小只读暴露建议（后续立项，本轮不改 Runtime）：adapter 在阻塞等待前发 `approval_request` 事件 → worker 原样转发总线 → UI 映射等待态。
2. **INTERRUPTED 无 emitter**：`TurnStatus.INTERRUPTED` 枚举存在但 worker 未发出；状态预留，不映射 cancelled。
3. **无 delta 路径**：web_agent / web_playwright 不发 `text_delta`，THINKING→GENERATING 迁移在该路径不发生；终态以 `turn_finished` 为准。
4. 工具摘要仅取真实 `tool_call` 事件的 `tool_name` 与参数摘要；不伪造进度百分比。
5. 数学公式 / 图片预览 / 执行结果卡片不在本组件范围。

## 8. 性能指标（须实测，禁止填理论值）

| 指标 | 目标 | 测量方法 |
|---|---|---|
| 事件到 UI 更新 P95 | ≤ 100ms | 探针记录事件 `timestamp` 到槽函数返回的耗时，≥50 次采样取 P95 |
| 单次主线程更新 P95 | ≤ 16ms | 槽函数内 `QElapsedTimer` 包裹重绘逻辑，P95 |
| 空闲额外 CPU 增量 | ≤ 0.5% | 空闲 10 分钟对比基线进程 CPU 占比（现有 0 状态条 vs 启用后） |
| 订阅数 | 每窗口最多 1 个 | 检索 `event_received.connect` / `bus.subscribe` 调用点；切会话前后计数 |
| 内存 | 不随 Turn 数持续增长 | 多轮 turn 后采样 RSS 趋于平稳；缓存条目按 session 数有界 |

## 9. 验收矩阵（17 项）

1. API Agent 正常生成；2. Web Agent 正常生成；3. Native/Codex 正常生成；4. 工具调用与完成；5. 等待授权（本轮标注无来源，不出现假等待态）；6. 用户停止；7. 正常完成；8. 异常失败；9. 意外中断（预留态，无 emitter 时不误显）；10. 快速切换两会话；11. 后台运行切回恢复真实状态；12. FocusWindow 与主窗口同步同一组件；13. 深色工作台下状态条仍为浅色卡且正文可读；14. 100/125/150/200% DPI 无重叠错位；15. 超长工具名 / 路径省略 + Tooltip 完整；16. 重复开关窗口无重复订阅；17. 空闲 10 分钟无 CPU 增量。

Mock 仅允许单元测试；端到端必须真实运行。
