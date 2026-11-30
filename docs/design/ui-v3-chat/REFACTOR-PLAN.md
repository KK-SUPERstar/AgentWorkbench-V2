# Chat UI V3 · 三组件重构方案与分阶段验收计划（REFACTOR-PLAN）

> 版本：v3.0.0-draft 配套实施方案。规范事实来源：`spec/DESIGN-SPEC.md`（§1 token、§2 字号、§3 布局尺寸、§4 配色、§5 组件规则、§6 密度、§7 硬禁止项、§8 待确认项）、`spec/tokens.json`、`spec/tokens.css`。根因与行号证据见 `ROOT-CAUSE.md`。
> 本轮约束：不修改任何 `.py` 源码、不改数据库 / Runtime / Adapter、不提交 Git；本文件只规定后续编码阶段怎么做、按什么门槛准出。
> 监督机制：独立复核流程、E/R/U 角色隔离、退回闭环见 `../SUPERVISION.md`，本计划只规定阶段 gate 与接口约定，不重复监督清单内容。

---

## 0. 边界：做什么、不碰什么

### 0.1 本轮（设计阶段）交付范围

仅三组 UI 组件及其在两个窗口挂载点上的接线适配：

| 组件 | 现状类 / 文件 | 拟调整 |
|---|---|---|
| 会话标题栏 | 主窗口头部多组 `Pill`（`main_window_v2.py:150–159`）、聚焦窗口头部（`focus_window_v2.py:128–134`） | 新增 `SessionHeader`，统一标题 / 路由 / 状态胶囊 / 指标 |
| 消息渲染 | `MessageWidget`（`components.py:464–523`）、`ToolCard`（`components.py:526–614`）、`ChatView`（`components.py:617–712`） | 重构三类语义消息、错误卡、系统通知、工具卡、粘底滚动 |
| 输入区 | `Composer`（`components.py:715–788`） | 多行自适应编辑区 + 独立工具栏 + IME 修复 |

### 0.2 明确不越界（以下改动一律禁止，见 §7）

- 不改 Session-Centric Runtime：`runtime/session_worker.py`、`runtime/manager.py`、`runtime/execution_recorder.py`、`runtime/budget.py`、`runtime/side_effects.py` 等。
- 不改 Adapter 层：`adapters/` 下任何文件，含 `pydantic_ai.py`、`web_agent.py`、`web_playwright.py`、`codex_*`。
- 不改数据库与持久化：`storage/database.py`、`storage/migrations.py`、`storage/repositories.py`、消息 / 工具调用 / 投递表结构；本轮不做数据迁移。
- 不改消息投递与协作拓扑：`messaging/bus.py`、`runtime/supervisor.py`、`tools/collaboration_tools.py`、`collaboration_members / collaboration_edges` 协议。
- 不改全局调度、Task 预算、外部副作用幂等边界的既有判定逻辑。
- 不引入 QML 重写、第三方富文本框架、独立 Web 后端等重型依赖（spec §0 非目标、§7 第 7 条）。

### 0.3 越界判定示例（出现即退回）

| 看似合理、实际越界的改动 | 应改为 |
|---|---|
| 为给错误卡加错误码而给 `messages` 表加列并写迁移 | 在 UI 映射层从既有 `metadata_json` / `turns.error` / 事件载荷解析；确需持久化字段时单独立项，不在本轮 |
| 为支持"停止"按钮去改 Adapter 的取消协议 | 仅在服务层已有取消接口时接线；无接口则按钮不渲染（spec §7 第 5 条） |
| 在 Runtime 里把异常链拆成"简述 + 码 + 详情"再落库 | 错误卡的结构化拆解放在 UI 呈现层；Runtime 入库口径保持不变 |
| 为统一配色直接改写 `design.py` 的 `LIGHT/DARK` 全表影响壳层 | 按 spec §1 与 §8.1 建议 A 方案：新增 `chat` 语义层，旧键保留为别名 |

---

## 1. 阶段总览（顺序固定，不可颠倒）

优先级与用户口径一致：**P1 中文输入法 → P2 Composer → P3 消息渲染体系 → P4 视觉 token 统一**。

| 阶段 | 名称 | 目标 | 关键产物 | 预估工作量 | Gate |
|---|---|---|---|---|---|
| P1 | 中文输入法专项修复 | 消除 preedit 与 placeholder 重叠；组词期不误发送；候选窗跟随；边界状态同步 | `Composer` 编辑框 IME 子类、事件 / 查询重写、测试矩阵证据 | 2.5–3 人日 | G1：IME 矩阵实机证据经独立复核通过 |
| P2 | Composer 重构 | 多行自适应、独立工具栏、草稿、发送 / 停止状态、上下文 chip | 新 `Composer` 布局与状态机、工具栏控件、草稿持久化 | 3–4 人日 | G2：Composer 交互与既有功能回归通过 |
| P3 | 消息渲染体系 | 三类语义区分、错误卡、系统通知、工具卡升级、增量渲染与粘底滚动 | `MessageWidget` / `ErrorCard` / `SystemNotice` / `ToolCard` / `ChatView` 新数据流 | 5–7 人日 | G3：长消息 / 流式 / 错误 / 工具卡 / 滚动证据通过 |
| P4 | 视觉 token 统一 | 字号 / 间距 / 圆角 / 配色 / 密度三档收口到 token，消除硬编码 | `design.py` chat 语义层、密度维度、QSS 选择器收敛 | 2–3 人日 | G4：token 覆盖率、对比度、双主题 + 密度走查通过 |

> 工作量为方案阶段估算，含实机取证与独立复核往返；不含 P3 中 Markdown / 公式 / Mermaid 等重型渲染器的引入决策（见 §6 预留项）。

---

## 2. P1 · 中文输入法专项修复（最先做）

### 2.1 目标

- 预编辑期立即隐藏 placeholder；`commit` / 取消组词后重新判定可见性（spec §5.5 IME 契约、`tokens.json → rules.placeholder_vs_preedit`）。
- Enter 用于确认候选词时绝不触发发送；`Esc` 取消组词后空输入恢复 placeholder。
- 候选窗口跟随光标；输入法切换、失焦、重聚焦状态正确同步。
- 不使用禁用输入法、强制 commit、定时清空、遮盖文字等规避手段（spec §7 第 1 条）。

### 2.2 涉及文件与函数（现状行段见 `ROOT-CAUSE.md` §2.1）

| 文件 | 现状函数 / 行段 | 改动 |
|---|---|---|
| `src/agent_workbench/ui/components.py` | `Composer.__init__` `718–767`；`Composer._submit` `774–779`；`Composer.eventFilter` `781–788` | 抽出编辑框为 IME 子类；维护 `_composing` 状态；eventFilter 发送前判状态 |
| `src/agent_workbench/ui/components.py` | 导入区 `7`、`9–26` | 引入 `QInputMethodEvent`、`QInputMethodQueryEvent`（或对应 `Qt.InputMethodQuery` 枚举） |
| `src/agent_workbench/ui/main_window_v2.py` | `Composer` 接线 `236`（`submitted.connect(_send)`） | 仅在需要时连接新信号；不改 `_send` 业务逻辑（`750–762`） |
| `src/agent_workbench/ui/focus_window_v2.py` | 接线 `144` | 同上；**注意该文件当前有用户未提交改动，接手前先核对工作树，不覆盖既有修改** |

### 2.3 接口 / 信号变化

| 名称 | 现状 | 新增 / 调整 | 说明 |
|---|---|---|---|
| `Composer.submitted` | `Signal(str)`（`components.py:716`） | **保留不变** | 对外发送文本信号，签名与槽函数 `_send(text)` 不动 |
| `Composer.composing_changed` | 无 | 新增 `Signal(bool)` | 组词状态进入 / 退出时发出；供工具栏状态、发送键可用性、后续草稿逻辑使用 |
| 编辑框 IME 子类 | 内联 `QPlainTextEdit`（`728`） | 抽出为模块内 `_ImePlainEdit(QPlainTextEdit)` | 重写 `inputMethodEvent`、`inputMethodQuery`、`focusInEvent`、`focusOutEvent`、`keyPressEvent` |
| `_composing` | 无 | 内部状态 `bool` | 仅组件内部使用，不对外暴露 |

### 2.4 行为约定（落地实现口径）

1. `inputMethodEvent(event)`：先读 `event.preeditString()` 与 `event.commitString()` 计算 `_composing = bool(preedit)`；在 `super().inputMethodEvent(event)` 前后各同步一次 placeholder 可见性；事件结束后若 preedit 为空、commit 已上屏，按 document 空判恢复。
2. placeholder 同步规则：可见 ＝ 非组词中 **且** `toPlainText()` 为空；预编辑期强制隐藏。提示词文案保留现有 i18n 取值，不新增文案。
3. `inputMethodQuery`：透传 `ImCursorRectangle / ImCursorPosition / ImAnchorPosition / ImSurroundingText` 给基类，并在需要时校正光标矩形（候选窗跟随）。
4. `eventFilter` / `keyPressEvent`：拦截 Enter / Return 前先判 `_composing`；组词中一律交给编辑器与输入法处理，不调 `_submit()`、不 `return True` 吞事件。
5. `Esc`：组词中由输入法 / 基类取消组词；取消后状态复位，空输入恢复 placeholder。
6. 失焦：`focusOutEvent` 复位 `_composing` 并同步 placeholder；重聚焦时重新读取 document 与输入法状态。
7. 粘贴 / 撤销 / 清空 / 多行：`textChanged` 后重新按规则判定 placeholder；不阻断既有编辑操作。

### 2.5 风险与回滚点

- **风险 R1**：`inputMethodEvent` 处理不当导致 commit 文本丢失或重复。缓解：`super()` 调用前后各同步一次状态；P1 内保留英文键盘 Enter 发送 / Shift+Enter 换行回归用例。
- **风险 R2**：候选窗跟随校正与既有滚动条几何冲突。缓解：仅透传基类查询，不自行计算屏幕坐标；偏移问题列入实机矩阵观察。
- **回滚点**：P1 单独成一个可 revert 的提交；改动集中在 `components.py` 内 Composer 区段与两个接线文件的信号连接，不触碰其他类。若复核退回，整体 revert 该提交即回到现状。

### 2.6 验收门槛（引用 spec）

- spec §5.5 IME 契约四条全部满足；§7 第 1 条规避手段零出现。
- 实机矩阵（详见 `SUPERVISION.md` IME 测试矩阵）：微软拼音 / 搜狗 / 微信输入法 / 英文数字键盘；候选确认、取消、切换、粘贴、撤销、失焦恢复；100/125/150/200% DPI 无重叠。
- 证据：连续中文输入录屏 + 各 DPI 截图 + 事件序列日志（`ROOT-CAUSE.md` §2.7 脚本思路）。
- 不准入：任一输入法在组词期出现 placeholder 重叠、或候选确认触发发送，即退回 P1，不进入 P2。

---

## 3. P2 · Composer 重构

### 3.1 目标

- 上层纯文本编辑区（16px/24，min 112 / max 320 自适应），下层独立工具栏（spec §5.5、§3）。
- 草稿持久化：切会话 / 切窗口不丢；Enter 发送、Shift+Enter 换行；空输入发送键 disabled；流式中发送键变停止（仅在已有取消接口前提下，否则不渲染停止态）。
- 工具栏容纳附件、工作目录、权限、模型、会话引用；**未实现能力不显示为可点击**（spec §5.2、§7 第 5 条）。

### 3.2 涉及文件与函数

| 文件 | 现状函数 / 行段 | 改动 |
|---|---|---|
| `components.py` | `Composer.__init__` `718–767`；`set_context` `769–772`；`_submit` `774–779` | 重排为编辑区 + 工具栏两层；高度自适应；状态机；草稿读写 |
| `components.py` | `IconButton`（类 `253`，`setFixedSize` `258`）；状态圆点 `Dot`（`70–75`） | 复用为工具栏 32×32 按钮；缺态按禁用 / 隐藏处理 |
| `main_window_v2.py` | 装配 `163–178`；`set_context` 调用 `566–568`；`submitted` 接线 `236` | 宽度口径改为 960；上下文入参沿用现有 `model_display_name / workspace_path / permissions` |
| `focus_window_v2.py` | 装配 `138–155`；`set_context` `200`；接线 `144` | 同上；保留既有未提交改动，不覆盖 |

### 3.3 接口 / 信号变化

| 名称 | 现状 | 新增 / 调整 | 说明 |
|---|---|---|---|
| `Composer.submitted` | `Signal(str)` | 保留 | 对外发送文本 |
| `Composer.composing_changed` | P1 新增 | 沿用 | 驱动发送键可用态 |
| `Composer.stop_requested` | 无 | 新增 `Signal()`（条件性） | 仅当服务层已有取消 / 停止会话接口时接线；无接口则不渲染停止按钮 |
| `Composer.draft_changed` | 无 | 内部信号（可不出组件） | 触发草稿防抖持久化 |
| `set_context(model, workspace, permissions)` | `769–772` | 扩展为可传模型名 / 目录 / 权限 / 会话引用；保留旧三参调用兼容 | chip 文案与可见性按真实后端能力渲染 |
| 编辑区高度 | `setFixedHeight(48)`（`730`） | `setMinimumHeight` / `setMaximumHeight` + 内容回调自适应；超出最大高度内部滚动 | 规格 §3：112/320（标准档），密度档见 §6 |

### 3.4 数据结构与状态

- Composer 内部状态机（对齐 `tokens.json → component_states.composer`）：`empty / composing / filled / streaming_locked / disabled`。
- 草稿：按 `session_id` 存 `QSettings`（UI 本地状态，不入业务库）；切会话保存当前草稿、加载目标会话草稿；发送成功后清除对应草稿。
- 工具栏各按钮的"已实现 / 未实现"清单须在 P2 启动前从服务层能力核实（`ROOT-CAUSE.md` §8 第 2 项），未实现项不渲染为可点击控件。

### 3.5 风险与回滚点

- **风险 R3**：自适应高度与滚动条、`QPlainTextEdit` 行高计算耦合。缓解：高度由内容 `document().size()` 驱动并夹在 min/max 之间；保留固定档位下限。
- **风险 R4**：草稿持久化与多窗口（主窗口 + focus 窗口）同会话并发。缓解：以会话为键，读取时取最新写入；并发写入冲突本轮按后写覆盖，不做同步协议。
- **回滚点**：P2 独立提交；`submitted` 信号签名不变，窗口侧 `_send` 不受影响；退回时 revert P2 提交，P1 的 IME 修复保留。

### 3.6 验收门槛

- spec §3 尺寸：圆角 16、min 112 / max 320、发送键 40×40、工具栏 32×32；§5.5 交互；§7 第 5 条无虚假按钮。
- 回归：英文 / 中文发送、Shift+Enter 换行、空输入禁用、切会话草稿保留、长输入内部滚动。
- 证据：双主题截图、长输入与草稿切换录屏、按钮可见性清单（已实现 / 未实现标注）。

---

## 4. P3 · 消息渲染体系

### 4.1 目标

- 显式区分三类内容：`model_reply`（模型回复）、`runtime_event`（工具 / 预算 / 交接等运行时事件）、`system_notice`（系统通知 / 错误）（spec §5.2）。
- 错误独立成卡：中文简述 + 错误码 + 可执行修复动作 + 默认折叠技术详情（spec §5.3）；禁止把完整异常堆栈当普通消息。
- 工具卡：工具名 / 参数 / 状态 / 耗时格式化 / 可折叠输出分区 / Diff 视图（spec §5.4）。
- 流式增量渲染，禁止整列表重建；用户上滚时禁止强制滚底（spec §7 第 3、4 条；`tokens.json → rules.sticky_bottom`）。

### 4.2 涉及文件与函数

| 文件 | 现状函数 / 行段 | 改动 |
|---|---|---|
| `components.py` | `MessageWidget.__init__` `464–518`；`_copy` `520–523` | 重构为身份头部（头像 / 名称 / 元信息 / 状态点）+ 正文 + 低干扰操作栏；按类别分派卡片类型 |
| `components.py` | `ToolCard.__init__` `526–596`；`_output` `598–609`；`_toggle` `611–614` | 头部信息升级；输出分区 / tab；耗时格式化；Diff 型渲染；状态枚举对齐 |
| `components.py` | `ChatView.__init__` `617–644`；`clear` `646–651`；`set_data` `653–680`；`_add` `682–683`；`_add_stream` `685–698`；`update_stream` `700–705`；`scroll_bottom` `707–712` | 增量追加 API；粘底判断；流式标签升级；按类别挂载对应组件 |
| 新增 | — | `ErrorCard`、`SystemNotice`、（P4 收口后）`SessionHeader` 对应组件类 |
| `main_window_v2.py` | `_load_chat` `536–542`；`update_stream` 调用 `855–857`；`_load_context` `544–570` | 适配新 ChatView API；事件到消息类别的映射在 UI 层完成 |
| `focus_window_v2.py` | `224–225`、`258` | 同上 |

### 4.3 接口 / 信号 / 数据结构变化

**ChatView 新 API（替代 `set_data` 全量重建口径）：**

| 方法 | 现状 | 新增 / 调整 | 说明 |
|---|---|---|---|
| `set_data(messages, tools, stream)` | `653–680` | 保留为"整表装载"入口，但内部改为按 `turn_id / seq` 复用已有组件，仅增删差异项 | 会话切换 / 历史回填时使用；不再无条件 `clear()` 全部重建 |
| `append_delta(text)` | 无（现 `update_stream` `700–705`） | 新增：向当前流式消息增量追加文本，不重建列表 | 替代逐 token `setText` 全量替换；内部做文本追加与排版刷新 |
| `set_pinned(pinned: bool)` | 无（现 `scroll_bottom` `707–712`） | 新增：记录用户是否粘底；`False` 时增量不自动滚底，显示"回到底部"浮标 | 上滚超过 8px 阈值解粘底（`tokens.json → rules.sticky_bottom`） |
| `render_message(spec)` | 无 | 新增：按类别规格渲染单条消息 / 事件 / 通知 | 类别由 UI 映射层从 `role + kind + metadata` 得出 |

**消息类别映射（UI 层派生，不改库表）：**

| 现有 `role` / `kind`（`enums.py:25–37`） | V3 类别 | 渲染组件 |
|---|---|---|
| `user` / `text`、`user` / `note`、`user` / `collaboration` | 用户气泡（`model_reply` 侧用户方） | 用户气泡 |
| `assistant` / `text` | `model_reply` | 助手开放式消息 |
| `system` / `note` | `system_notice`（失败 / 错误进一步进 `ErrorCard`） | `SystemNotice` / `ErrorCard` |
| `tool`、`tool_call`、`tool_result` | `runtime_event` | `ToolCard` |
| 协作 / 交接 / 预算 / 审批类事件 | `runtime_event` | 对应事件组件（未实现者先以 `SystemNotice` 中性呈现，不造假控件） |

**数据结构：**

- 不新增数据库字段。V3 类别、错误码、修复动作、trace id 等从既有 `Message.metadata`（`entities.py:235`）、`Turn.error`、工具调用字段与事件载荷在 UI 映射层解析。
- 若后续确需持久化结构化错误码，单独立项做迁移；本轮仅在映射层预留 `error_code / action / trace_id` 读取位。

### 4.4 错误卡结构（spec §5.3 落地口径）

四段固定：①中文简述 ②错误码（等宽 12px，如 `HTTP 401`；无码则隐藏该段）③可执行修复动作（有对应设置页则给跳转；无后端能力则为说明文本，不做按钮）④技术详情（默认折叠，限高滚动，含 trace id / 时间 / 精简堆栈）。异常链文本来自既有入库内容，不在 UI 层重新抓取堆栈。

### 4.5 工具卡升级（spec §5.4）

- 头部：状态图标 + 工具名 14px/500 + 参数摘要等宽 12px + 状态（运行中 / 完成 / 失败 / 待审批 / 跳过）+ 耗时格式化（`duration_ms` → `0.2s / 4.2s`，缺失显 `-`）+ 展开箭头。
- 展开区：输出 / 错误 / stdout 分区或 tab，等宽 14px，最大高 320 超出滚动；Diff 型工具（`apply_patch` 等）渲染 unified diff，`+ / −` 着色 + 统计 `+12 / −3`。
- 状态枚举对齐 `ToolCallStatus`（`enums.py:40–46`）与 `tokens.json → component_states.tool`。

### 4.6 风险与回滚点

- **风险 R5**：增量渲染与 `QTextDocument` 局部更新复杂度高，长消息排版抖动。缓解：流式消息先用增量文本控件承载，定稿后再重排为结构化消息；不在流式中途做 Markdown 全量解析。
- **风险 R6**：粘底判断与程序主动滚底（切会话、发送新消息）冲突。缓解：区分"用户解粘"与"程序粘底"两类标记；发送 / 切换会话时主动恢复粘底。
- **风险 R7**：老会话历史 `kind` 取值不全，映射落到默认类别。缓解：映射表带兜底分支（未知类别按 `system_notice` 中性呈现），并在验收时抽样历史会话核对。
- **回滚点**：P3 按 `消息类别映射 → ErrorCard/SystemNotice → ToolCard 升级 → 增量渲染与粘底` 顺序拆成多个可 revert 提交；`ChatView` 旧方法保留到 P3 末再删除，便于逐项退回。

### 4.7 验收门槛

- spec §5.1–5.4 组件规则；§7 第 2、3、4、5 条；错误卡不得直出堆栈；工具卡含状态 / 耗时 / 折叠 / Diff。
- 证据：长消息、流式增量、工具调用、错误卡片展开 / 折叠、上滚不强制滚底、多会话切换、窗口缩放的真实截图与录屏；历史会话抽样核对记录。

### 4.8 消息渲染 V3.1 增补：MessageRenderer 抽象

> 本节对应附件 §三 / §五 / §六 的渲染与复制诉求，技术边界以 `CONFLICT-ADJUDICATION.md` §1 探针矩阵为准；偏好冲突（字号 / 配色 / 渲染范围）在裁决清单拍板前，不改变 spec 冻结默认值。
> 锚点说明：`components.py` 已含外部在途的停止按钮代码，行号较首轮快照下移；本节引用一律用 `类名 + 方法名 + 代码摘录`，不沿用旧行号。

#### 4.8.1 抽象定位与输入输出

- 新增组件层抽象 `MessageRenderer`（落在 `components.py` 同层，供 `ChatView` 内部实例化）：
  - **输入**：原始 Markdown 字符串 `raw`、消息类别（`model_reply / runtime_event / system_notice`，映射口径见 §4.3）、当前主题 token 快照。
  - **输出**：只读富文本控件（`QTextBrowser` 子类实例），可选中、可复制、链接可点。
- **原始 Markdown 自持**：渲染控件所在 widget 实例持有 `self._raw_markdown`；屏幕上的富文本是渲染产物，复制源是 raw 字符串，两者分离——重排 / 换主题不影响复制内容。
- **预留挂点**：图片 / 文件预览块、公式块、结果卡片在 renderer 接口上预留扩展位，本批次不实现（见 §6 与裁决清单 §3）。

#### 4.8.2 富文本选型与原生边界

- **选型**：`QTextBrowser`（只读、文本可选中、链接可点）+ `QTextDocument.setMarkdown` 原生子集；不引入第三方 Markdown 解析库（`requirements.lock` 现状无 markdown/mistune 类依赖，spec §0 不引重型依赖）。
- **原生可用子集**（探针实测，证据 `artifacts/acceptance/ui-v3-chat/G0-r2/qt-markdown-dump.html`）：H1–H6；粗体 / 斜体 / 行内代码（span 样式序列化）；无序列表 + ≥2 层嵌套；有序列表；代码块 `<pre>`；表格 `<table>`；超链接 `<a>`；分隔线 `<hr>`；图片语法解析为 `<img>` 标签。
- **后处理样式层补齐**（不新增解析器）：
  - 引用块：原生降级为缩进普通段落，后处理识别引用段落补左边框 + 浅底；
  - 代码块容器：合并相邻独立 `<pre>` 为统一容器，补语言标签栏、边框底色与内边距；
  - 表格：识别首行补表头样式 / 背景，边框颜色由样式层覆盖原生硬编码 `border=1`；
  - 链接色：覆盖原生硬编码 `#0000ff` 为 brand token；
  - 文档默认 9pt：渲染前显式设置字号 / 字体族 token，不沿用默认。
- **代码着色**：`Pygments 2.21.0` 已锁定于 `requirements.lock` 且已装入 venv，但 `src` 全目录无 import。本轮只设计 Pygments 适配层接口（语言识别 → token 着色 → 回退无着色），**不写着色调用代码**；适配层未接入前代码块以等宽字体 + 容器底色中性展示。
- **明确不做**：LaTeX 公式、Mermaid、远程图片预览、行内 HTML 标签渲染（被转义，保持转义）。

#### 4.8.3 复制升级（复用现有链路，不重造）

- 现状链路（`MessageWidget` 内）：`QToolButton`（文案"复制"）→ `clicked.connect(lambda: self._copy(text))` → `_copy()` 内 `QApplication.clipboard().setText(text)`。本批次保留该按钮与 `_copy` 方法，只升级复制源与反馈。
- 升级口径：
  1. 复制完整 raw Markdown（`self._raw_markdown`），保留表格 / 代码块 / 列表的原始 Markdown 文本；
  2. 不复制消息时间、助手名称、工具卡片内容；
  3. 点击后按钮短时反馈"已复制"，随后还原；
  4. 流式未完成时，可复制当前已生成的 raw 片段；
  5. 附件提到的"有帮助 / 重新生成"按钮：后端能力未实现，**不渲染为可点击控件**（spec §7 第 5 条）；后续具备接口再挂。

#### 4.8.4 流式增量渲染

- 流式期：复用增量文本载体承载当前 raw 片段，不逐 token 重建 widget、不跑完整 Markdown 后处理；
- 定稿后：调用 `MessageRenderer` 对完整 raw 一次性重排为结构化富文本；
- 顺序约束：不打乱既有消息顺序、不改动工具卡位置；滚动行为遵循粘底判断（§4.6 R6、`tokens.json → rules.sticky_bottom`）；
- 增量期间复制：复制当前已生成 raw（§4.8.3 第 4 条）。

#### 4.8.5 双窗口共用

- `MessageRenderer` 与消息组件落在 components 层；`main_window_v2.py`、`focus_window_v2.py` 均经 `ChatView` 导入复用同一套渲染代码，不复制第二份实现。
- 两窗口 composer 最大宽现状 920 / 820，与 960 基线的偏差在 P4 收口（§5.3.3），不在渲染层分叉。

#### 4.8.6 验收矩阵（附件 §7 场景，真实文本实跑）

| # | 场景 | 预期 | 证据形式 |
|---|---|---|---|
| 1 | 长篇技术报告 | 分段 / 标题层级清晰，容器内滚动，不重建整列表 | 长文本截图 + 流式录屏 |
| 2 | 多级标题 H1–H6 | 六级层级与字重 / 字号递增符合 token | 截图对照 spec §2 |
| 3 | 嵌套列表（≥2 层） | 缩进层级正确，marker 正常 | 截图 |
| 4 | Markdown 表格 | 边框 / 表头样式 / 内边距可读，列宽自适应 | 截图（light + dark） |
| 5 | 多语言代码块 | 等宽字体、容器底色、语言标签；着色未接入时中性展示 | 截图 |
| 6 | 超长代码 | 超出最大高度内部滚动，不撑破消息列 | 滚动录屏 |
| 7 | 引用与链接 | 引用有左边框 / 浅底；链接色为 brand token，可点击 | 截图 + 点击记录 |
| 8 | 中英混排 | 字体 fallback 链生效，无乱码 / 缺字 | 截图 |
| 9 | 流式中复制 | 定稿前可复制当前 raw，格式完整、不含元数据 | 操作录屏 + 剪贴板内容核验 |
| 10 | 深色可读性 | 按基线双主题达标（正文对比度 ≥ 4.5:1）；附件"暗色下白底黑字卡片"属 C2 待拍板项，不在本轮验收 | 双主题截图 + 对比度记录 |

#### 4.8.7 风险与回滚点

- **风险 R8**：`setMarkdown` 解析与预期 Markdown 方言存在差异。缓解：以 §1 探针矩阵为回归基线，每类构造样本入库对比 dump 产物。
- **风险 R9**：后处理遍历 `QTextDocument` 在长消息下卡顿。缓解：后处理只在定稿后一次性执行；流式期不跑样式补齐与着色适配。
- **风险 R10**：外部链接点击缺少白名单 / 确认策略。缓解：本轮链接点击行为沿用 `QTextBrowser` 默认；外部打开策略与安全确认列入后续，不在本轮放开新行为。
- **回滚点**：`MessageRenderer` 为独立组件类；`MessageWidget` 现有 `QLabel` 渲染路径保留到 P3 末再删除，可逐项 revert。

---

## 5. P4 · 视觉 token 统一

### 5.1 目标

- 字号 / 行高 / 间距 / 圆角 / 颜色全部收口到 token，组件内不散落硬编码颜色与字号（spec §1、§7 第 6 条）。
- 浅色 / 深色 / 跟随系统三模式沿用 `ThemeManager`；新增紧凑 / 标准 / 舒适三档密度，与主题正交（spec §1.4、§6）。
- 完成与 `spec/tokens.json`、`tokens.css` 的逐项对齐。

### 5.2 涉及文件与函数

| 文件 | 现状 | 改动 |
|---|---|---|
| `design.py` | `DARK` `11–44`；`LIGHT` `46–79`；`QSS` 模板 `81–248`；`ThemeManager` `258–310`；`install_theme` `313–321` | 新增 `chat` 语义层字典；旧键保留为别名；新增密度读取与插值；全局基准字号按 §2 调整 |
| `components.py` | 各组件 `setStyleSheet` 硬编码字号 / 颜色 / 圆角（见 `ROOT-CAUSE.md` 证据表 B/C/D 组） | 改为读取 token 拼接；新增对象名（objectName）走 QSS 选择器 |
| `main_window_v2.py` / `focus_window_v2.py` | 头部多组 Pill、9px hint 文案（`175–178` / `151–154`） | 状态收口进 `SessionHeader`；hint 合并为低干扰辅助信息 |

### 5.3 spec → 现有 `design.py` 键 / QSS 选择器 / 组件方法 映射表

> 现状键名见 `design.py:11–79`；V3 语义键以 `spec/tokens.json → color / typography / layout / shape / sizes` 为准。落地时旧键保留别名，不删壳层在用键。

#### 5.3.1 颜色

| V3 token（tokens.json） | 现状 `design.py` 键 | QSS 选择器 / 作用位置 | 落地组件方法 |
|---|---|---|---|
| `chat_bg` | `surface`（light `48` / dark `13`） | `QScrollArea` 对话区背景、`#ChatColumn` | `ChatView` 容器背景 |
| `nav_bg` | `surface_2`（light `49`）/ `surface`（dark `13`）；**新增**语义键 | `#SessionHeader`、侧栏导航 | `SessionHeader` 背景 |
| `bubble_user` | `surface_2`（light `49` / dark `14`） | `QFrame#UserBubble` | `MessageWidget` 用户卡片样式 |
| `border` | `line`（light `52` / dark `17`） | 卡片 / 输入框 / 工具卡边框 | 各卡片 frame 样式 |
| `border_soft` | `line_soft`（light `53` / dark `18`） | 次级分隔、hover 边框 | 工具卡 / chip |
| `text` | `text`（light `54` / dark `19`） | 全局 `QWidget`（`design.py:83–87`） | 正文组件 |
| `text_secondary` | `text_2`（light `55` / dark `20`） | 辅助文字选择器 | 元信息 / 说明 |
| `brand` | `lime`（light `57` / dark `22`） | `#Primary`、状态点、发送键 | `Composer.send`、状态胶囊 |
| `brand_accent` | `lime`（dark `22`）；light 新增强调色 `#C8F26B` | 高亮 / 选中描边 | 选中态、头像描边 |
| `selected` | `selection_bg`（light `78` / dark `43`）派生 | `:selected` / 选中背景 | 列表项 / 选中消息 |
| `hover` | `surface_3`（light `50` / dark `15`）派生 | `:hover` | 操作栏 / 工具栏按钮 |
| `code_bg` | `tool_bg` 派生（light `69` / dark `34`） | 代码块 / 等宽区 | 代码块、工具卡 body |
| `tool_bg` / `tool_head` | `tool_bg`（light `69` / dark `34`）/ `tool_head`（light `70` / dark `35`） | `QFrame#ToolCard`、头部按钮 | `ToolCard` |
| `error_bg / error_border / error_text` | `red_soft / red` 派生（light `63–64` / dark `28–29`） | `QFrame#ErrorCard` | `ErrorCard` |
| `success` | `green`（light `67` / dark `32`） | 状态成功色 | 工具 / 会话状态 |
| `warning` | `amber`（light `65` / dark `30`） | 状态警告色 | 预算阻断 / 待审批 |

#### 5.3.2 字号 / 行高（spec §2，tokens.json `typography`）

| 用途 | 规格 | 现状位置 | 落地位置 |
|---|---|---|---|
| 对话正文 16 / 28 / 400 | §2 正文 | `components.py:506` 12.5px/1.65 | `MessageWidget` 正文样式方法 |
| 输入框 16 / 24 / 400 | §2 输入 | `components.py:733` 12.5px | `_ImePlainEdit` 样式 |
| 会话标题 20 / 28 / 600 | §2 标题 | 无独立组件 | `SessionHeader` 标题 |
| Agent 名称 15 / 22 / 500 | §2 名称 | `components.py:483` 9.5px | `MessageWidget` 助手头部 |
| 辅助说明 14 / 20 / 400 | §2 辅助 | `components.py:759` 9px 等 chip | 工具栏 / chip |
| 时间 / 指标 12.5 / 18 / 500 | §2 指标 | `components.py:488,576` 9px | 操作栏 / 工具卡耗时 |
| 代码 14 / 22 / 400 | §2 代码 | `components.py:592` 10px | 代码块 / 工具卡 body |

#### 5.3.3 布局 / 形状（spec §3、§6，tokens.json `layout / shape / sizes`）

| 项 | 规格（标准档） | 现状位置 | 落地位置 |
|---|---|---|---|
| 内容最大宽 960 | §3 | `components.py:627` 860 | `ChatView.column` 最大宽 |
| 输入框最大宽 960 | §3 | `main_window_v2.py:168` 920 / `focus_window_v2.py:143` 820 | 两窗口 Composer 最大宽 |
| 消息间距 30（24/36） | §3、§6 | `components.py:632` 12 | `ChatView.layout` spacing，按密度取值 |
| 页面左右 padding 24（20/32） | §6 | `components.py:624` 18 | `ChatView` 外层 margins |
| 用户气泡圆角 16 / 内边距 12×14 | §3 | `components.py:512` 10px / `477` 12,9,12,10 | 用户气泡样式 |
| 输入框圆角 16 | §3 | `components.py:726` 14px | Composer 外框 |
| 输入框 min/max 112/320 | §3 | `components.py:730` 固定 48 | 编辑区高度约束 |
| 发送键 40×40 / 图标 18 | §3 | `components.py:737–738` 30×30 / 16 | 发送按钮 |
| 头像 32×32 | §3 | 无 | 助手 / 用户头像 |
| 卡片圆角 12 / 工具卡圆角 10 | §3 | `components.py:512` 10 / `536` 8 | 错误卡 / 通知卡 / 工具卡 |

### 5.4 兼容性说明

**主题三模式与密度维度共存：**

- 主题沿用 `ThemeManager.mode`（`system / light / dark`）与 `resolved_mode()`（`design.py:271–280`），QSettings 键 `ui/theme`（`design.py:263,289`）不变。
- 密度新增为正交维度：QSettings 键 `ui/density`（`compact / standard / comfortable`，默认 `standard`）；读取后注入组件间距 / 内边距 / 高度 token，**字号不随密度变化**（spec §6）。
- 主题切换仍走 `theme_bus.changed`（`design.py:251–255`）与 `connect_theme` 死对象保护（`design.py:324–365`）；密度切换复用同一 bus 或新增低密度信号，不另起持久化机制。

**老会话数据：**

- `messages` 表现有 `role / kind / content / metadata_json / created_at`（`entities.py:227–236`，仓储映射 `repositories.py:137–148`）；`tool_calls` 表现有状态 / 耗时 / 输出字段。本轮**不加列、不做迁移**。
- V3 类别与错误结构化字段全部在 UI 映射层从既有字段派生；映射层对未知 `kind` 走兜底分支。
- 若 P3 验收发现历史数据缺少必要元信息，仅记录缺口清单，不在本批次补库。

### 5.5 风险与回滚点

- **风险 R8**：改 `design.py` 全局 QSS 影响壳层其它页面（spec §8.1 已列 A/B 方案抉择）。缓解：按建议 A 方案新增 `chat` 语义层，壳层旧值不动；改前用既有页面截图做基线对比。
- **风险 R9**：密度档位在窄窗口与高 DPI 下间距溢出。缓解：三档数值来自 spec §6，验收覆盖 100/125/150/200% DPI 与最小窗口宽度。
- **回滚点**：P4 先加 token 层与别名（不改外观），再逐组件切换引用；每类组件一个可 revert 提交。token 层可整体回滚到现状硬编码。

### 5.6 验收门槛

- spec §1 单一 token 源、§7 第 6 条：组件内检索不到散落 `#RRGGBB` 与硬编码字号（token 定义处除外）。
- 双主题 + 三密度走查；正文对比度 ≥ 4.5:1（`tokens.json → rules.min_body_contrast_*`）。
- 证据：双主题、三密度截图；token 覆盖率检索结果；对比度测量记录。

---

## 6. 预留项与后续批次（本批次不实现）

以下能力在 spec §5 中列为方向，但依赖渲染器选型或后端补齐，本批次只做接口预留与中性呈现，不提前造假：

| 能力 | 本批次处理 | 前置条件 |
|---|---|---|
| Markdown 基础集（标题 / 粗斜体 / 行内代码 / 列表 / 表格 / 代码块容器 / 链接 / 分隔线 / 引用样式） | P3 经 `MessageRenderer` 落地（范围待 C5 拍板）；流式期增量载体，定稿后重排 | 不引第三方解析库；缺口走后处理样式层（§4.8.2） |
| 代码语法着色 | 仅设计 Pygments 适配层接口，本轮不写调用代码 | 适配层接入随后续迭代；未接入前中性等宽展示 |
| 数学公式 / Mermaid / 图片附件预览 | 不渲染；以源码文本中性展示，接口预留挂点 | 独立模块单独立项（裁决清单 §3） |
| Diff 视图 | 工具卡 Diff 型先行（P3）；消息级 Diff 后续 | 工具输出含统一 diff 结构 |
| 终端输出分区 | 工具卡 stdout/stderr/result 分区先行 | 现有工具调用字段够用 |
| 工具审批交互 | 展示"待审批"态；审批按钮仅在服务层有审批接口时接线 | 审批后端链路确认 |
| 附件上传 / 拖拽 | 工具栏按钮按能力清单隐藏或禁用 | 附件后端与存储链路补齐 |
| 跨会话消息 / 任务交接组件 | 复用协作事件事件流；专属卡片后续迭代 | 事件载荷结构确认 |
| 停止 / 中断 | 仅在已有取消接口时提供停止按钮 | 服务层取消能力核对 |

---

## 7. "不做的事"清单（禁止越界项）

1. 不改 Runtime 调度、会话工作循环、预算判定、副作用幂等边界。
2. 不改 Adapter 适配逻辑、模型探测、连接状态判定。
3. 不改数据库 schema、不写迁移、不改仓储读写口径。
4. 不改消息投递总线、协作拓扑、订阅与交接协议。
5. 不引入 QML、第三方富文本框架、独立 Web 后端或其它重型 UI 依赖。
6. 不用 Mock / 模拟数据充当验收证据；不把服务可用当模型能力验证（对齐 `AGENTS.md` 验收红线）。
7. 不在 UI 上把未实现后端能力渲染为可点击控件。
8. 不删除既有功能：复制、会话切换、上下文 chip、工具卡展开等既有能力在重构后须保留等价行为。
9. 不在设计冻结前进入任何编码；不并行颠倒阶段顺序（不得先做视觉再补 IME）。
10. 不覆盖 `src/agent_workbench/app.py`、`src/agent_workbench/ui/focus_window_v2.py` 当前用户未提交改动；接手这两个文件前先核对工作树差异。

---

## 8. 阶段 Gate 与用户确认点衔接

### 8.1 Gate 流程（与 `SUPERVISION.md` E/R/U 隔离规则一致）

| Gate | 时点 | 准入条件 | 准出判定 | 角色 |
|---|---|---|---|---|
| G0 设计冻结 | 编码前 | 浅 / 深高保真原型、根因报告、本计划、监督清单齐备；spec §8 待确认项由用户答复 | 用户确认视觉方向与配色收口方案（A/B）、派生色、助手常驻信息、默认密度 | U |
| G1 IME 准出 | P1 完成后 | IME 矩阵实机证据 + 事件序列日志齐备 | 独立复核者 R 按矩阵逐条重跑，无重叠 / 无误发送；退回项重做后复跑 | R 裁决，U 终审 |
| G2 Composer 准出 | P2 完成后 | 交互证据 + 能力清单 + 回归结果 | R 核对尺寸 / 自适应 / 草稿 / 无虚假按钮；`submitted` 链路回归通过 | R / U |
| G3 消息体系准出 | P3 完成后 | 长消息 / 流式 / 错误卡 / 工具卡 / 滚动 / 多会话证据 | R 核对三类语义、错误卡折叠、增量渲染、粘底行为 | R / U |
| G4 视觉 token 准出 | P4 完成后 | 双主题三密度走查 + token 检索 + 对比度记录 | R 核对无硬编码、对比度达标、壳层页面未被误伤 | R / U |

### 8.2 冻结前必须回答的确认点（spec §8，本计划不替用户决定）

1. 配色收口：A 方案（新增 chat 语义层、壳层保留旧值，建议）/ B 方案（直接改写 `LIGHT/DARK`）。
2. 派生色（`code_bg / tool_bg / error_* / success / warning`）是否接受 tokens.json 推导值。
3. 助手消息是否常驻头像与模型名。
4. 密度默认档是否取"标准"。

### 8.3 回退与衔接约定

- 任一 Gate 退回：E 在后续 round 修复，R 重新跑判定方法并记录实测值；旧证据保留不删（`SUPERVISION.md` §1.2）。
- 阶段间不跳步：G1 未通过不进入 P2；P2 未通过不进入 P3，依此类推。
- 每个阶段提交粒度可独立 revert；跨阶段共用的 token 层在 P4 才落地，P1–P3 如需颜色先临时引用既有 `design.py` 键，避免提前收口。
