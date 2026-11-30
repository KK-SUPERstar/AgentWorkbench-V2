# FloatingExecutionStatusBar 实施交付报告

> 范围：只做运行状态 UI；未重构 Runtime / SessionWorker / Adapter / 数据库 / 消息持久化。
> 基线分支：`main`；venv `G:\AgentWorkbench\.venv`（Python 3.12.16，PySide6 6.12.0）。

## 1. 修改 / 新建文件清单

| 文件 | 类型 | 一句话说明 |
|---|---|---|
| `src/agent_workbench/ui/execution_status_bar.py` | 新建 | `FloatingExecutionStatusBar(QWidget)` 组件：事件归一、有界内存缓存、状态机、浅色卡视觉、停止态复用 UiBridge、点击发 `open_details_requested`；公开 `set_maximum_width(w)` 由窗口接线传入宽度上限，组件不写死 920/820。 |
| `src/agent_workbench/ui/main_window_v2.py` | 增量修改 | WorkbenchPage 内把状态条放进与 Composer 同构的居中 row（stretch + 状态条(20) + stretch），`setMaximumWidth(920)`，水平外边距 24 与 composer_wrap 对齐；`_load_context` 调 `set_session`；`_dispatch` 转发 `feed`；会话删除 `forget_session`；点击信号接现有 Inspector。 |
| `src/agent_workbench/ui/focus_window_v2.py` | 增量修改（在途 resize 改动逐字保留） | 同构居中 row，`setMaximumWidth(820)`，水平外边距 18；`refresh()` 调 `set_session`；`_on_event` 转发 `feed`；点击接现有 Inspector；未重复订阅总线。 |
| `tests/test_execution_status_bar.py` | 新建 | 12 项单元测试：真实 EventBus + UiBridge，Mock 仅用于停止回调。 |
| `artifacts/acceptance/ui-v3-chat/status-bar/measure_status_bar.py` | 脚本 | 事件→槽返回 P95、槽内重绘 P95、空闲 CPU 对比实测脚本。 |
| `artifacts/acceptance/ui-v3-chat/status-bar/screenshot_status_bar.py` | 脚本 | 01–07 为组件 + 简化容器；08/09 在临时数据目录真实 `AppService` + 真实 `MainWindowV2` / `FocusWindowV2` 内截图。 |

未改动：`runtime/`、`adapters/`、`application/`、`storage/`、`security/`、消息持久化、Composer 草稿与输入行为；未新增 Migration；未新增第二套停止/会话状态机；未 git commit。

## 2. 组件设计与事件 → UI 状态映射

组件结构（对应 DESIGN.md §2）：

- 信号：`open_details_requested = Signal(str)`，携带 `session_id`；点击触发，状态条本身不做停止/暂停。
- 公开方法：`feed(event: RuntimeEvent)`（窗口转发，不自行订阅总线）、`set_session(session)`（切会话刷新并从缓存恢复）、`refresh_from_session(session)`（按 `session.status` 归一）、`forget_session(session_id)`、`current_state()`、`is_shown()`、`settle()`（停动画，截图/验收用）。
- 内存缓存：`_states: dict[session_id, dict]`，有界 32 条（超限按 `updated_at` 淘汰）；字段：主状态、动作标题、辅助描述、Agent 名、工具名/参数摘要、暂停标记、是否见过 delta、在途工具 call_id、错误、时间戳。
- 停止态：只读 `bridge.is_stopping(sid)`，监听 `bridge.stop_state_changed`；不新建停止集合。

### 2.1 RuntimeEvent → UI 状态映射表（实现口径，冻结口径见 DESIGN.md §3）

| UI 状态 | 来源事件 / 字段 | 派生与覆盖 |
|---|---|---|
| `IDLE`（隐藏，释放布局空间） | 无活动 turn；`session_status ∈ {idle, ended}`；`turn_finished` 完成态 2.5s 后 | 无活动即不显示。 |
| `THINKING` | `turn_started(turn_id)`；其后未收到 `assistant_delta`；`session_status ∈ {queued, running}` | web_agent / web_playwright 无 delta，停留 THINKING 直到 `turn_finished`（已知限制）。 |
| `GENERATING` | 首个及之后 `assistant_delta(text, turn_id)` | 首个 delta 从 THINKING/TOOL_RUNNING 迁入；后续 delta 保持。 |
| `TOOL_RUNNING` | `tool_call(tool_call{call_id, tool_name, args, …})`；未配对 `tool_result` | 按 `call_id` 配对；`tool_result` 回退到 GENERATING（有 delta）或 THINKING。 |
| `WAITING_APPROVAL` | **无真实来源，本轮不进入** | `codex_approval` 是决策结果通知（accept/decline/granted/auto_answer），非阻塞等待态；feed 收到不改状态。 |
| `STOPPING` | `bridge.is_stopping(sid)` + `stop_state_changed` | 复用 `_stopping`；bridge 在 `turn_finished` 或 `session_status ∈ {idle, failed, paused, ended}` 时清除，清除后按终态收敛。 |
| `COMPLETED` | `turn_finished(status=completed)` | 单次 QTimer 2500ms 后隐藏；新活动事件取消定时器。 |
| `FAILED` | `turn_finished(status=failed, error=…)` | 保留到新 turn / 关闭；错误取首行简述，不渲染堆栈。 |
| `INTERRUPTED` | 预留；`turn_finished(status=interrupted)` | 当前 worker 无 emitter；`cancelled`（用户停止 / 预算暂停）**不映射** INTERRUPTED。 |
| `PAUSED_AUX`（辅助徽标） | `session_status=paused`（预算上限 / 协作暂停） | 叠加在当前态徽标上，非主状态。 |

### 2.2 Agent 名三级回退（DESIGN §3.2）

1. `session.agent_snapshot["name"]`；2. `session.name`；3. adapter 路由显示名：`pydantic_ai→API Agent`、`web_playwright→Web Agent`、`codex→Codex Agent`、`a2a→A2A Agent`。

### 2.3 多会话隔离

事件先按 `event.session_id` 写缓存；后台会话只更新缓存不渲染；切回时从缓存恢复；切会话不产生新总线订阅；每窗口仅一次 `event_received` 连接（沿用窗口现有 `_on_event`）。

### 2.4 与 DESIGN.md 的实现差异（不绕过口径）

- **省略号**：`QLabel` 无 `elideMode`，采用字符级截断（主标题 32 字、辅助 56 字），完整内容进 Tooltip；未伪造进度百分比。
- **宽度口径**：组件保留 `setMinimumWidth(320)`；最大宽由窗口接线经 `set_maximum_width` 传入（主窗口 920、Focus 820），组件类内不写死数值。状态条与 Composer 同构居中 row（`addStretch(1)` + 控件(20) + `addStretch(1)`），水平外边距与 `composer_wrap` 对齐（主 24、Focus 18）；宽窗口下状态条左右边界与 Composer 对齐、同宽上限，窄窗口下两者一起收窄到 ≥320。
- **淡入淡出**：同一控件只能挂一个 `QGraphicsEffect`（1 级柔和阴影已占用），未实现 120–180ms 透明度淡入；显隐为直接切换。呼吸改为图标底色轻交替（1200ms），并受系统动画开关门控。
- **状态切换过渡**：Qt QSS 不支持颜色/尺寸过渡，状态切换为即时，未伪造 150–220ms 过渡动画。
- **空闲 CPU 采样**：按 5s 窗口（DESIGN 写 10 分钟），口径 `process_time 增量 / wall_time 增量`；见 §4。

## 3. 自动化测试结果

- 基线（改动前）：`pytest -q` → **118 passed in 70.93s**，原始输出 `pytest-baseline.txt`。
  - 备注：任务书/设计文档记基线 115，以当前工作树实测 118 为准。
- 新增状态条测试：`pytest tests/test_execution_status_bar.py -q` → **12 passed in 2.08s**，原始输出 `pytest-new-tests.txt`。
- 全量（改动后）：`pytest -q` → **132 passed in 69.46s**，原始输出 `pytest-after.txt`；既有测试未破坏。

覆盖点：turn_started→THINKING；首个 delta→GENERATING；tool_call→TOOL_RUNNING 且 tool_result 回退；completed→COMPLETED 2.5s 定时器后隐藏；failed→FAILED 保留；bridge 停止态→STOPPING；A 会话事件不落 B 条；切会话从缓存恢复；Agent 名三级回退；超长工具名/路径省略 + Tooltip 完整；`codex_approval` 不进入等待态；切会话总线订阅数不增长。

## 4. 性能实测（原始输出见 `measure-results.txt`）

测量方法（`measure_status_bar.py`）：真实 EventBus + UiBridge + 组件；60 次采样；
- 端到端：`perf_counter` 包裹 `bus.emit`（含总线派发、信号、`feed` 槽返回）；
- 槽内重绘：`QElapsedTimer` 包裹 `_render()`；
- 空闲 CPU：`process_time` 增量 / wall_time 增量，条隐藏 vs 显示各 5s；
- 环境：Windows 11 (10.0.22000)，Python 3.12.16，Qt 3.12.16150.1013，屏幕 2560×1440，DPR 1.0，逻辑 DPI 96.0。

| 指标 | 实测 | DESIGN §8 目标 | 结论 |
|---|---|---|---|
| 事件→槽返回 P95 | 2.181 ms（median 0.278，max 3.109） | ≤ 100 ms | 达标 |
| 槽内重绘 P95 | 2.324 ms（median 0.260，max 3.488） | ≤ 16 ms | 达标 |
| 空闲 CPU 增量 | 0.00%（隐藏 0.00% / 显示 0.00%） | ≤ 0.5% | 达标 |
| 订阅数 | 每窗口 1 个 `event_received`；状态条不持总线订阅 | 切会话不增长 | 达标（测试断言） |

## 5. 截图清单（`screenshots/`）

| 文件 | 内容 |
|---|---|
| `01-thinking.png` | THINKING：思考中…，brain 图标，思考徽标。 |
| `02-generating.png` | GENERATING：正在生成回复，zap 绿色图标。 |
| `03-tool-running.png` | TOOL_RUNNING：执行工具 + `shell · cmd=ls -la /workspace`，工具徽标。 |
| `04-stopping.png` | STOPPING：正在停止，琥珀色停止图标，停止中徽标（bridge 停止态）。 |
| `05-completed.png` | COMPLETED：已完成，绿色对勾，完成徽标。 |
| `06-failed.png` | FAILED：执行失败 + 首行错误（已 redact），红色告警，失败徽标。 |
| `07-dark-workbench-card.png` | 深色工作台背景下状态条仍为固定浅色卡，正文可读。 |
| `08-main-layout.png` | 真实 `MainWindowV2` 布局：左侧会话栏 + 顶栏 + 消息区 ↔ 状态条 ↔ Composer；状态条与 Composer 左右对齐、同宽上限 920。 |
| `09-focus-layout.png` | 真实 `FocusWindowV2` 布局：侧栏 + 消息区 ↔ 状态条 ↔ Composer + 右侧运行检查器；状态条与 Composer 左右对齐、同宽上限 820。 |

截图环境与 §4 一致。01–07 为真实组件 + 简化容器（`ChatView` / `Composer`）；08/09 在临时数据目录下构造真实 `AppService`（真实 `EventBus` / `UiBridge`）与真实 `MainWindowV2` / `FocusWindowV2`，窗口侧栏、顶栏、Inspector 等真实壳层均出现在画面中；事件由脚本经总线合成，未接上游模型、未伪造模型输出。

## 6. 已知限制与未覆盖项

1. **WAITING_APPROVAL 无真实事件来源**：`codex_approval` 为结果通知；pydantic_ai / web_agent / web_playwright 不发审批事件。本轮不渲染等待授权态；后续需 adapter 在阻塞等待前发 `approval_request`，worker 转发总线后再映射（DESIGN §7.1）。
2. **INTERRUPTED 无 emitter**：枚举保留；`cancelled` 不映射中断。
3. **无 delta 路径**：web_agent / web_playwright 不发 `text_delta`，THINKING→GENERATING 迁移不发生，终态以 `turn_finished` 为准。
4. **端到端真实模型生成项未在无凭据环境跑通**：08/09 构造了真实窗口壳层与真实 `AppService` 会话记录，但 turn 事件由脚本经总线合成，未接入上游模型；01–07 与性能脚本为真实组件 + 简化容器；未伪造模型输出。
5. **DPI 档位未截图实测**：环境 DPR 1.0 / 96 DPI；125/150/200% 缩放仅按逻辑像素规格实现，未在多档位逐一截图验收。
6. **内存 RSS 长时趋势未采样**：缓存按 session 数有界（32 条），未做长时多轮 turn 的 RSS 平稳性测量。
7. **动画降级**：淡入淡出与颜色过渡因 Qt 单 graphics-effect / QSS 限制未实现（见 §2.4）；呼吸仅图标底色交替。
8. 数学公式 / 图片预览 / 执行结果卡片不在本组件范围；工具摘要仅取真实 `tool_call` 的工具名与参数摘要。
