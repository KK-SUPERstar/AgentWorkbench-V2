# AgentWorkbench UI/UX 专项重构方案

> 状态：**设计提案，待确认**。本轮只新增 `docs/design/` 下的原型、令牌和截图，**未修改** `src/agent_workbench/ui`，也未触碰 Runtime、数据库、Adapter、A2A 协议或任何业务逻辑。
>
> 目标不是“换一层皮”，而是在不改业务的前提下，把桌面端从“Qt 控件拼装”升级为可长期维护的 Agent 工作台：信息层级清楚、状态可读、创建路径统一、协作关系可见、独立窗口与主窗口一致。

---

## 1. 结论先行

推荐方向：**Graphite Workbench**。

- **暗色优先**，石墨黑画布 + 分层表面，低饱和、少边框，用层级和留白建立结构。
- **单一信号色 lime `#C8F26B`**，只用于 live / active / 选中 / 进度 / 焦点，不铺满整行。
- **三栏工作台**：64px 图标 rail + 292px Agent 列表 + 自适应会话区 + 320px Run Inspector。
- **统一创建入口**：一个 `New agent`，左侧 API / Web / Native / A2A 四张路线卡，右侧渐进式表单；账号、模型、权限都收进对应路线，不再散落在工具栏。
- **工具调用回到对话流**：每条工具调用是一张可折叠的内联卡片，不再是聊天区下方固定 5 列表格。
- **拓扑用 n8n 式画布，但节点是精致的 Agent 卡片**：bezier 边、活跃投递 lime 虚线、右侧 Node Inspector、底部 Delivery 时间线、右下 minimap。
- **Supervisor 从“两张表”改成“态势页”**：KPI、被监督 Agent、告警流、规则开关，先看清楚再介入。
- **独立窗口是同一套组件的 focus 模式**：一个窗口服务一个 Agent，内部管理多个 thread，不再复制一套聊天实现。

已完成的 6 屏高保真预览：

| 屏幕 | 说明 |
| --- | --- |
| `#workspace` | 主工作台：Agent 列表、内联工具卡、composer、Run Inspector |
| `#new-agent` | 统一创建 Agent：四路线卡 + Web 账号 + 权限开关 |
| `#topology` | 多 Agent 拓扑：节点、活跃边、Node Inspector、Delivery 时间线 |
| `#supervision` | Supervisor 态势：KPI、watch list、alert feed、rules |
| `#focus` | 独立 Agent 窗口：无全局 rail，左侧 threads，中间对话，右侧 inspector |
| `#system` | Design System：色板、字号、间距、组件示例 |

![主工作台](ui-v2/screenshots/workspace.png)

---

## 2. 现状审查：问题不在“不好看”，在结构

以下问题来自 `src/agent_workbench/ui` 现有源码和真实运行截图，不是主观审美判断。

### 2.1 全局动作没有主次

`main_window.py` 顶部工具栏目前是 11 个等权重文字动作：新建会话、独立窗口、模型管理、Codex 账号、Web 账号、新建协作、任务、监督、恢复、记忆、刷新。

后果：

- “新建 Agent”这种最高频动作，和“刷新”“恢复”混在同一层级。
- 用户每次都要先读一遍 11 个词，再决定点哪里。
- 账号管理、模型管理、协作创建这些“设置类”动作常驻主界面，稀释了工作台。

### 2.2 会话列表把状态编码进整行颜色

现有列表每行把“名称 / 状态 / 模型”拼成两三行，并整行按状态染色；状态色多，列表宽度在 230–380px 之间浮动。

后果：

- 颜色一多，就没有颜色是“重要”的。
- 没有 Running / Attention 过滤，Agent 一多只能靠扫。
- 没有任务进度，看不出“它现在做到哪一步”。

### 2.3 聊天区不可读，也不可操作

聊天区是 `QTextBrowser` 渲染 HTML，用户/助手/系统消息都做成带左边框的色块；没有消息最大宽度、没有时间、没有复制/重试/引用。

后果：

- 长文每行过宽，阅读疲劳。
- 出错后无法从消息上直接重试或引用。
- 系统消息和助手消息视觉权重相同，主次不清。

### 2.4 工具调用与对话割裂

工具调用是聊天区下方固定 5 列 `QTableWidget`（工具/状态/退出码/耗时/结果），最大高度 190px；表格边框和表头常驻，输出被截断。

后果：

- 用户读“我改了什么”时，视线要在聊天和表格之间来回跳。
- 表格只能看摘要，看不到完整输出，也无法和某一条助手消息对应。
- 这是当前界面“像管理后台、不像 Agent 工作台”的最大来源之一。

### 2.5 创建表单是“字段堆叠”

`SessionDialog` 最小宽度 560，`QFormLayout` 一次展示约 11 行：名称、模型、Agent 类型、Web 账号、工作目录、读取/写入/终端/危险命令/记忆 5 个复选框、系统提示。

后果：

- 路由专属字段常驻或禁用，用户不知道哪些跟自己有关。
- 认知负担高，创建失败时也不知道错在哪。
- Web 账号、Codex 账号、模型管理各自是独立对话框，创建路径被切成四段。

### 2.6 管理类对话框几乎都是“表格 + 底部一排按钮”

- `TaskManager` 980×520，8 列表格。
- `SupervisorDialog` 900×580，两个 `QTableWidget` Tab。
- `CollaborationDialog` 680×620，成员勾选 + 发起/配对下拉 + 边表格。

后果：

- 没有搜索、筛选、空状态、批量操作、行内状态。
- 表格是“数据库视图”，不是“任务视图”。
- 协作关系只能靠边表格理解，没有拓扑。

### 2.7 样式绕过主题，颜色和圆角不统一

`SessionWindow` 状态 badge 硬编码 `#e8f0fe/#1a4d8f`、`#fff3cd/#8a5a00`；note 用 `#666`；事件日志用 `Consolas`；恢复提示用 `#a05a00`。

后果：

- 改一次主题要全文件搜 hex。
- 同一个“警告”在不同窗口是不同黄色。
- 暗色模式无法整体切换。

### 2.8 Qt 默认控件感明显

- 没有图标体系，工具栏是纯文字。
- 下拉箭头、复选框、表头、滚动条都是原生样式。
- 全局 13px，没有 display / h1 / body / micro 的层级。
- 焦点态只有蓝色边框，没有统一的 focus ring。
- 没有暗色模式，没有过渡动画。

### 2.9 独立窗口复制了一套实现

`session_window.py` 复制了聊天、工具表、按钮逻辑，和主窗口视觉与交互不一致。

后果：

- 同一个 Agent 在主窗口和独立窗口看起来像两个产品。
- 修一次 UI 要改两处，长期必然漂移。

### 2.10 能力可见性不足

- 没有常驻右侧 Inspector；任务、预算、权限、模型、线程信息散落在独立 Task 窗口和 `SessionWindow` 侧栏。
- 协作/拓扑只有表单和边表格，没有可视化画布。
- Supervisor 只有配置表和告警表，没有态势总览。

### 2.11 现有真实界面参考

| 场景 | 现有截图 |
| --- | --- |
| 主窗口 | `../../artifacts/acceptance/web_gui_main.png` |
| Web 账号管理 | `../../artifacts/acceptance/web_gui_accounts.png` |
| 新增 Web 账号 | `../../artifacts/acceptance/web_gui_new_account.png` |
| 新建会话 | `../../artifacts/acceptance/web_gui_new_session.png` |
| Codex 主窗口 | `../../artifacts/acceptance/codex_gui_main.png` |
| Codex 账号 | `../../artifacts/acceptance/codex_gui_account_redacted.png` |
| Codex 新建会话 | `../../artifacts/acceptance/codex_gui_new_session.png` |
| 工具循环对话 | `../../artifacts/acceptance/web_09_tool_loop_chat.png` |

---

## 3. 设计方向：Graphite Workbench

### 3.1 参考什么，不照搬什么

| 参考 | 借用 | 不照搬 |
| --- | --- | --- |
| Codex App | 近乎单色的冷静界面、Agent 身份常驻、底部 composer、执行过程可折叠 | 不把一切都做成终端；不牺牲中文可读性 |
| Cursor | 命令面板、紧凑侧栏、键盘优先、diff 内联 | 不把 IDE 的菜单密度搬进工作台 |
| Linear | 层级先于边框、状态用点和 pill、列表行内信息克制 | 不用它的紫色品牌色；不做成 issue 跟踪器 |
| n8n | 节点画布、连线、缩略图、运行态高亮 | 不做“彩虹端口 + 大圆角玩具节点”；节点必须是 Agent 卡片 |

### 3.2 五条原则

1. **Calm density**：层级先于边框。能用背景分层、间距、字重解决的，不加边框。
2. **Agent-first**：Agent 的身份、路线、当前任务、权限，在任何一个界面都可见。
3. **Inline evidence**：工具调用、diff、退出码留在对话流里，不另开表格。
4. **Earned color**：颜色只表达状态。lime 只给 live / active / 选中 / 进度 / 焦点；路线色只出现在 6px 圆点、badge、节点图标。
5. **Local trust**：Runtime、工作目录、权限始终可见；危险操作必须经过确认。

### 3.3 为什么是暗色优先

- 这是长时间盯着执行日志、diff、拓扑的桌面工具，暗色能降低大面积白底的刺激。
- 暗色更容易用“表面分层”建立结构，而不是靠边框。
- 仍然定义 light tokens；是否提供浅色主题作为可选模式，见第 10 节待确认项。

### 3.4 视觉基调

- 画布：`#0B0D10`，接近石墨黑，不是纯黑。
- 表面：`#111419` → `#151920` → `#1A1F27` → `#202630`，四层足够。
- 边框：`#252B35`，只用在需要分隔的地方；大量使用 `#1C2129` 的软分隔。
- 文字：主 `#EDF0F4`，次 `#A9B2BF`，弱 `#7C8797`。
- 主按钮：近白 `#EDF0F4` + 深色文字，避免“每个按钮都在发霓虹光”。
- 信号色：lime `#C8F26B`；路线色 blue `#7FA6FF` / purple `#C7A6FF`；危险 `#FF7B72`；警告 `#F3C56B`；成功 `#78E0A5`。

---

## 4. 信息架构

### 4.1 全局导航

左侧 64px 图标 rail，只放 6 个一级目的地：

1. **Workbench**：Agent 列表 + 会话 + Inspector。
2. **Topology**：多 Agent 协作拓扑。
3. **Tasks**：所有 Task / Turn / Delivery 的集中视图。
4. **Supervision**：Supervisor 态势与告警。
5. **Memory**：记忆条目与作用域。
6. **Settings**：模型、连接、运行时、外观。

底部：当前用户、设置、帮助。全局 `New agent` 固定在顶部工具栏右侧，不放在 rail。

### 4.2 为什么把账号管理收进 Settings

账号不是“每次工作都要看的动作”，而是“配置一次”的资源。

- Web 账号、Codex 账号、API Key、A2A endpoint 统一放到 **Settings → Connections**。
- 新建 Agent 时只显示“已连接 / 未连接”，点 “Manage” 跳到对应连接页。
- 主界面不再出现“Web 账号”“Codex 账号”“模型管理”三个并列按钮。

### 4.3 工作台三栏

```
┌──────┬────────────────┬──────────────────────────────┬──────────────────┐
│ rail │ Agent list     │ Conversation                 │ Run Inspector    │
│ 64   │ 292            │ flexible, max-width 790      │ 320              │
│      │ filter/search  │ thread + inline tools        │ task/runtime/perm│
│      │ 6 agents       │ composer max-width 920       │ context/actions  │
└──────┴────────────────┴──────────────────────────────┴──────────────────┘
```

- 顶部 56px：面包屑（Workspace / 项目 / Agent）、命令面板入口、Running 计数、Local 状态、New agent。
- Agent 列表：搜索、All / Running / Attention 分段、每行 2 行（名称 + 路线/模型/任务进度），选中行只加左侧 2px lime 条和表面色，不整行染色。
- 会话区：消息最大宽度 790；用户 prompt 卡片化；助手消息纯文本；工具调用内联卡片。
- Inspector：当前任务、模型、工作目录、thread、权限、context、Pause/Stop。可折叠；折叠后会话区自动扩宽。

### 4.4 命令面板

`Ctrl+K` 打开，统一承载：

- 新建 Agent / 新建 thread。
- 切换 Agent、切换页面。
- 打开模型、连接、任务、记忆。
- 执行 “Pause all”“Resume last”“Open workspace”。

这样工具栏可以从 11 个动作降到 3–4 个可见动作，其余进命令面板。

---

## 5. Design System

### 5.1 三层令牌

`tokens.css` 已按三层组织，Qt 侧建议用同一份 Python dict 生成 QSS：

```
primitive  →  graphite / white / lime / blue / purple / red / amber / green / spacing / radius
semantic   →  canvas / surface / border / text / signal / focus / selection
component  →  button-primary-bg / input-border / agent-row-selected / tool-card-bg / graph-node-border
```

约束：

- widget 内不允许写 hex；只能引用 semantic 或 component token。
- 状态色只允许从 `signal-*` 取。
- 圆角只允许 6 / 8 / 10 / 14 / 18 五档；不允许随手 4px、7px。
- 间距只允许 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40。

### 5.2 色板

| 角色 | Token | 值 | 用途 |
| --- | --- | --- | --- |
| Canvas | `--canvas` | `#0B0D10` | 最底层画布 |
| Surface | `--surface` | `#111419` | 侧栏、Inspector |
| Surface raised | `--surface-2` | `#151920` | 卡片、输入框 |
| Surface hover | `--surface-3` | `#1A1F27` | hover、选中 |
| Surface strong | `--surface-4` | `#202630` | 强选中、分段控件 |
| Border | `--border` | `#252B35` | 需要分隔的边界 |
| Border soft | `--border-soft` | `#1C2129` | 列表分隔、卡片内分隔 |
| Text primary | `--text` | `#EDF0F4` | 标题、正文强调 |
| Text secondary | `--text-2` | `#A9B2BF` | 正文 |
| Text muted | `--text-3` | `#7C8797` | 辅助信息 |
| Signal live | `--lime` | `#C8F26B` | 运行、选中、进度、焦点 |
| Route API | `--blue` | `#7FA6FF` | API 路线 |
| Route Native | `--purple` | `#C7A6FF` | Native / Codex |
| Danger | `--red` | `#FF7B72` | 失败、停止、危险 |
| Warning | `--amber` | `#F3C56B` | 告警、等待 |
| Success | `--green` | `#78E0A5` | 完成、通过 |

### 5.3 字体

| 层级 | 字号/行高 | 用途 |
| --- | --- | --- |
| Display | 28 / 34 | 页面主标题（Supervision） |
| H1 | 20 / 28 | 弹窗标题、页面标题 |
| H2 | 15 / 22 | 卡片标题、Agent 名称 |
| Body | 13 / 20 | 正文、聊天 |
| Small | 11.5 / 18 | 辅助信息、表格 |
| Micro | 9.5 / 14 | badge、时间、标签 |
| Code | 11 / 18 | 路径、diff、命令 |

字体族：

- UI：`Segoe UI Variable Text` → `Segoe UI` → `Microsoft YaHei UI` → `PingFang SC`。
- 展示：`Segoe UI Variable Display`。
- 代码：`Cascadia Code` → `Consolas` → `Microsoft YaHei UI`。

### 5.4 间距、圆角、阴影

- 间距：4 / 8 / 12 / 16 / 20 / 24 / 32 / 40。
- 圆角：6（control）/ 8（small）/ 10（card）/ 14（modal）/ 18（composer）。
- 阴影只用于浮层：modal `0 30px 90px rgba(0,0,0,.55)`，composer `0 12px 34px rgba(0,0,0,.25)`。
- 卡片默认无阴影，只靠表面色和 1px 软边界。

### 5.5 图标

- Lucide 线性图标，描边 1.7。
- 三档：16 / 18 / 20；同一行不混用。
- 图标必须配文字或 tooltip；不允许只有图标没有语义。
- 路线图标：API `cpu`、Web `globe`、Native `terminal`、A2A `flow`。

### 5.6 动效

- hover：120ms。
- 面板展开/折叠：180ms，`cubic-bezier(.2,.8,.2,1)`。
- modal：240ms，淡入 + 8px 上移。
- 活跃边：虚线流动 1.6s，`prefers-reduced-motion` 下停止。
- 不使用弹跳、缩放超过 1.02 的动效；不做“炫技动画”。

### 5.7 组件清单

| 组件 | 形态 | Qt 映射 |
| --- | --- | --- |
| `AppShell` | rail + sidebar + main + inspector | `QWidget` + `QHBoxLayout` |
| `Rail` | 64px 图标导航 | `QToolBar` 或自绘 `QWidget` |
| `AgentListItem` | 2 行，路线 badge，状态点，进度条 | `QStyledItemDelegate` |
| `StatusDot` / `StatusPill` | 6px 点 / 9.5px pill | 自绘 `QWidget` |
| `RouteBadge` | 路线色 + 9.5px 文本 | `QLabel` 子类 |
| `MessageList` | 最大宽度 790，消息间距 14 | `QScrollArea` + `MessageWidget` |
| `ToolCallCard` | 头部 34px，body 可折叠 | `QWidget` 子类 |
| `Composer` | 18px 圆角，底部 chips + send | `QWidget` 子类 |
| `InspectorSection` | label + content，可折叠 | `QWidget` + `QPropertyAnimation` |
| `Field` | label + input + inline error | `QWidget` 子类 |
| `ToggleRow` | 图标 + 标题/说明 + switch | `QWidget` 子类 |
| `PathPicker` | 路径 + Browse + 校验 | `QWidget` 子类 |
| `SegmentedControl` | All / Running / Attention | `QPushButton` + `QButtonGroup` |
| `CommandPalette` | 输入 + 分组结果 + 键盘 | `QDialog` + `QListView` |
| `EmptyState` | 图标 + 一句解释 + 主操作 | `QWidget` 子类 |
| `Toast` | 底部居中，3s 消失 | `QWidget` + `QTimer` |
| `GraphView` | 缩放/平移/选择/minimap | `QGraphicsView` |
| `GraphNode` | 218px Agent 卡片 | `QGraphicsItem` |
| `GraphEdge` | bezier + 状态 + 标签 | `QGraphicsPathItem` |

![Design System](ui-v2/screenshots/system.png)


---

## 6. 关键页面设计

### 6.1 Workbench

![主工作台](ui-v2/screenshots/workspace.png)

**Agent 列表**

- 顶部搜索：`Search agents, tasks, messages`，`Ctrl+K`。
- 分段：All 6 / Running 2 / Attention 1。
- 行结构：
  - 第一行：名称（13px，600）+ 右侧 chevron。
  - 第二行：路线 badge（API / Web / Native / A2A）+ 状态点 + 当前动作（如“运行 pytest”）。
  - 选中行底部：4px 进度条，lime，表示当前 task 进度。
- 选中：`surface-3` + 左侧 2px lime 条；不整行染绿。
- 空状态：`No agents yet` + `New agent`。
- 顶部 `New agent` 是主 CTA，近白底、深色文字；列表内不再重复放置。

**会话区**

- 顶部：`Workspace / 计算器项目 / Codex Builder`，右侧 Running 2、Local、New agent。
- 消息：
  - 用户：`surface-2` 卡片，12px 圆角，who 行 10.5px。
  - 助手：28px 头像 + 纯文本，最大宽度 790，正文 13/20，强调用 600 字重，不用彩色块。
  - 系统：10.5px muted，居中或左对齐，不抢视线。
- 工具卡：
  - 头部：图标 + 工具名（600）+ 参数（mono，muted）+ 状态（done/exit 1）+ 耗时。
  - body：等宽 11/18，diff 行用 green/red；默认显示前 8 行，底部 `Open full output →`。
  - 失败：头部状态红色，body 保留 stderr 前 3 行，不弹窗。
- composer：
  - 18px 圆角，max-width 920。
  - 底部：附件、权限 chip（Read + Write）、工作目录 chip、Agent/模型 chip、send。
  - Enter 发送，Shift+Enter 换行；输入 `/` 打开命令。
- 右侧 Inspector：
  - Agent 身份卡（头像、名称、路线、模型、状态）。
  - Current task：标题、Step 3 of 5、进度条。
  - Runtime：Model / Workspace / Thread / Elapsed。
  - Permissions：Read / Write / Terminal / Dangerous，开启用 lime tag。
  - Context：12.4K / 18K，进度条用 blue，超过 80% 变 amber。
  - 底部 Pause / Stop，Stop 用红色描边。

### 6.2 统一 New Agent

![统一创建](ui-v2/screenshots/new-agent.png)

**结构**：1080×730，左侧 300px 路线卡，右侧表单。

**左侧四张路线卡**

| 路线 | 副标题 | 选中后右侧变化 |
| --- | --- | --- |
| API | Any OpenAI-compatible model | 显示 provider / model / API key 状态 |
| Web | Browser profile + web account | 显示 Open WebUI 账号、浏览器目录 |
| Native | Codex / local coding agent | 显示 ChatGPT 账号、repo、sandbox |
| A2A | Remote agent endpoint | 显示 endpoint、agent card、capability scope |

每张卡：34px 图标 + 名称 + 一句解释 + 选中 check。未配置的路线显示 `Set up`，不隐藏。

**右侧表单（单页渐进，不做多步 wizard）**

1. **Identity**：名称、可选描述。
2. **Connection**：按路线显示账号/端点；已登录显示绿色 `Logged in` + `Manage`。
3. **Workspace**：路径选择 + 校验（必须存在、必须可写，取决于权限）。
4. **Permissions**：Read / Write / Terminal / Dangerous 四个 `ToggleRow`，默认 Read-only。
5. **Advanced**（折叠）：system prompt、memory scope、task budget、model override。
6. 底部固定：`Read-only by default · Workspace required · Runtime unchanged` + Cancel / Create。

**关键交互**

- 切换路线不丢已填名称；只重置路线专属字段。
- 字段错误内联显示，不用 `QMessageBox`。
- Create 按钮在名称/路径/连接未就绪时禁用，并在按钮下给一句原因。
- Web 账号未登录时，Create 变为 `Connect account`，点击跳到 Settings → Connections，不在这里弹登录表单。

### 6.3 Topology

![拓扑](ui-v2/screenshots/topology.png)

**画布**

- 背景：`#0B0D10` + 22px 点阵，透明度 0.35。
- 左上：项目名、task id、耗时。
- 右上：agent 数 / edge 数、搜索、Pause all、New edge。
- 左下：缩放工具栏（放大、缩小、fit、100%）。
- 右下：minimap，当前视口用 lime 描边。
- 底部：74px Delivery 时间线，横向滚动，显示时间、from → to、状态。

**节点**

- 218×约 120，`surface` 96% 不透明，1px `#2A313C`，10px 圆角。
- 头部：28px 路线图标 + 名称（12px，600）+ `...` 菜单。
- 第二行：路线 badge + 模型名（9.5px）。
- 第三行：当前任务（11px，2 行截断）。
- 底部：状态点 + 文案 + 进度条。
- 选中：1px lime 55% + 外发光 0 0 0 3px lime 8%。
- 运行中：节点图标带 6px lime 点；失败：红色点；等待：amber。

**边**

- 默认：`#39414D`，1.3px，bezier。
- 活跃投递：lime 虚线，1.6s 流动；边上小标签 `task` / `review` / `patch`。
- pending：amber 虚线。
- 点击边：右侧 Inspector 显示 edge 详情（from/to、payload、delivery id、重试）。
- **v1 建议只读 + 选中检查**；拖拽连线/编辑边放 v1.1，避免第一版把交互复杂度拉满。

**Node Inspector**

- 310px，右侧。
- Agent 身份、Current step、Last delivery（From / Edge / Status）、Permissions、Open chat / Stop。
- 没有选中节点时显示项目级摘要，不留空白。

### 6.4 Supervision

![Supervisor](ui-v2/screenshots/supervision.png)

**顶部 KPI 四卡**

- Watched agents 5（3 supervisors · 2 remind only）
- Open alerts 2（1 high · 1 warning）
- Auto paused 0（No intervention in 24h）
- Checks today 128（0 model calls · rules only）

**Agents under watch**

- 行：头像 + 名称 + 路线/模型 + 当前任务 + 状态 pill + 监督模式（Remind / Auto pause）+ chevron。
- 状态：Running / Attention / Idle / Watching。
- 点击行打开该 Agent 的 Inspector 或独立窗口。

**Alert feed**

- 每条：状态点 + 标题（12px，600）+ 一句解释 + 时间 + `Open agent →`。
- resolved 条目降到 40% 对比度，不删除，保留审计。
- 顶部 `Live` pill，表示规则本地执行、不轮询模型。

**Rules**

- 四个开关：Repeated tool failure、Turn failed、Budget exceeded、Delivery uncertain。
- 默认 Auto-pause off；文案明确“Alerts never stop a task without your authorization”。

**补充图表**

- 左下：Signals evaluated · last 7 days，柱状图。
- 右下：Alert volume · 7 days，折线图。
- 这两块是为了让页面在 1600×1000 下不出现大片空白，也让“规则是否有效”有趋势可看。

### 6.5 独立 Agent 窗口

![独立窗口](ui-v2/screenshots/focus.png)

**定位**：一个窗口服务一个 Agent，窗口内部管理多个 thread；不是主窗口的缩小版。

- 1180×820 默认；记住位置/大小/最后 thread。
- 无全局 rail；标题栏显示 Agent 名 + 项目 + Running。
- 左 248px：Agent 身份、当前 task、Sessions 列表、New thread、Local runtime。
- 中间：thread 标题 + thread id + Live；同一套消息/工具卡/composer。
- 右 300px：Run Inspector。
- 底部：Suggested next actions（Add edge-case tests / Show full diff / Explain the fix），`Tab to accept`。
- 关闭窗口不停止 task；从主窗口再次打开同一 Agent 时聚焦已有窗口，不创建第二个。
- 窗口内 `Ctrl+N` 新 thread；`Ctrl+W` 关闭窗口；`Ctrl+Shift+W` 关闭所有 Agent 窗口。

**多会话管理**

- 主窗口 Agent 列表点击 = 切换该 Agent 的当前 thread。
- 独立窗口左侧 Sessions 列表 = 该 Agent 下的 thread。
- 主窗口和独立窗口共享同一个 thread 数据；不复制 runtime。
- 同一 Agent 同时只允许一个“前台窗口”，避免两个窗口同时发消息造成竞态。

### 6.6 Tasks / Memory / Settings（本轮未单独出图，但已定结构）

**Tasks**

- 顶部：All / Running / Blocked / Done；搜索；时间范围。
- 列表：Task 标题、Agent、状态、预算使用、最后更新、Delivery 数。
- 右侧：Task 详情 + Turn 时间线 + 预算 + 恢复/取消。
- 替代现有 980×520 的 8 列表格。

**Memory**

- 左：作用域树（Global / Project / Agent）。
- 中：记忆条目列表，支持搜索、标签、来源。
- 右：条目详情 + 编辑 + 删除确认。
- 明确显示“这条记忆被哪些 Agent 使用”。

**Settings**

- Models：provider、model、context window、默认用途。
- Connections：API keys、Web accounts、Codex account、A2A endpoints。
- Runtime：worker 数、日志级别、工具超时、危险命令策略。
- Appearance：Dark / Light / Follow system、密度、reduced motion。

---

## 7. 四条 Agent 路线统一

不新增 A2A 协议能力；A2A 作为既有路线保留，只在 UI 上统一入口、身份、权限和状态呈现。

| 维度 | API | Web | Native (Codex) | A2A |
| --- | --- | --- | --- | --- |
| 身份 | provider + model | browser profile + account | ChatGPT account + repo | remote agent card |
| 连接 | API key | Open WebUI / browser profile | Codex auth | endpoint + auth |
| 模型 | 可选 | 由 adapter 决定，只读 | 锁定 Codex | 由远端声明 |
| 执行 | 本地 runtime | 浏览器 + 本地工具 | 本地 repo / sandbox | 远端 |
| 权限 | Read/Write/Terminal/Dangerous | Read/Write/Terminal | sandbox / approval | capability scope |
| 失败面 | provider error | login / selector / timeout | sandbox / patch | network / remote error |
| UI 差异 | 模型选择器 | 账号 + 浏览器目录 | 账号 + repo + sandbox | endpoint + capability |

统一规则：

- 所有路线共用同一个 `New agent` 入口和同一个 `Agent` 身份卡。
- 路线只决定“连接”和“权限”两段表单，不决定整个界面。
- 账号状态统一用 `Connected / Not connected / Expired` 三态。
- 运行状态统一用 `Running / Waiting / Attention / Idle / Failed` 五态。
- 错误统一在 Agent 行、Inspector、Tool card 三处可见，不弹独立错误窗。

---

## 8. Qt 落地方式

### 8.1 主题

`theme.py` 从“一个大 QSS 字符串 + 12 个颜色常量”改为：

```
tokens.py        # primitive / semantic / component 三层 dict
qss_builder.py   # tokens -> QSS，带缓存
theme.py         # apply_theme(app, mode="dark"|"light")
```

- widget 内禁止 hex；需要动态色时调用 `theme.color("signal.live")`。
- `QPalette` 同步设置，避免原生控件在暗色下闪白。
- `QToolTip`、`QMenu`、`QScrollBar`、`QComboBox` 下拉、`QCheckBox` 必须显式样式化。

### 8.2 组件

第一批必须落地的组件（按依赖顺序）：

1. `StatusDot` / `StatusPill` / `RouteBadge`
2. `Field` / `ToggleRow` / `PathPicker` / `SegmentedControl`
3. `AgentListItem` + delegate
4. `MessageList` + `MessageWidget` + `ToolCallCard`
5. `Composer`
6. `InspectorSection`
7. `EmptyState` / `Toast`
8. `CommandPalette`

### 8.3 聊天区改造

现状 `QTextBrowser` 只能渲染 HTML，无法承载“复制/重试/引用/折叠工具卡”。

建议：

- v1：`QScrollArea` + `QVBoxLayout`，每条消息一个 `MessageWidget`；工具卡是 `ToolCallCard` 子控件。
- 长 thread 只渲染最近 200 条，向上滚动时懒加载。
- 不做 `QListView` + `setIndexWidget`，因为交互控件多、回收复杂。
- 保留一个 `AW_UI_V2_CHAT=0` 的 feature flag，可回退到旧 `QTextBrowser`，降低迁移风险。

### 8.4 Inspector 与布局

- 主窗口用 `QSplitter`：`sidebar | conversation | inspector`。
- sidebar 可拖 240–360，默认 292；inspector 可拖 280–380，默认 320。
- 折叠 inspector 用 `QPropertyAnimation` 180ms；尊重 `QStyleHints` 的 reduced motion（若可用）。
- 独立窗口用同一个 `WorkspaceView`，只是不实例化 rail，sidebar 变成 thread 列表。

### 8.5 拓扑

- `QGraphicsView` + `QGraphicsScene`，节点 `QGraphicsItem`，边 `QGraphicsPathItem`。
- 节点位置只做 UI 持久化（JSON），不写数据库；如果当前没有位置字段，先用 `QSettings` 按项目存。
- 边的路由用 cubic bezier；节点移动时重算 path。
- 缩放 25%–200%，`fitInView` 到内容；minimap 用第二个 `QGraphicsView` + 简化 rect。
- 不引入 WebView / HTML，保证离线、性能和一致的输入行为。

### 8.6 对话框

- 普通校验：字段内联错误，不用 `QMessageBox`。
- 破坏性操作：保留确认弹窗，按钮文案用中文（`停止任务` / `取消`），默认焦点在“取消”。
- 所有 `QDialogButtonBox` 的 `OK/Cancel/Save` 统一替换为中文，或直接自绘底部按钮。
- `SessionDialog` 拆成 `NewAgentDialog`，删除 11 行 `QFormLayout`。

### 8.7 图标与字体

- Lucide SVG 放 `resources/icons/`，通过 `QSvgRenderer` 着色。
- 16/18/20 三档；`QIcon` 需要提供 `normal/disabled` 两种颜色。
- 字体回退链已在 tokens 中定义；启动时检测 `Segoe UI Variable` 是否存在，不存在则降级。

---

## 9. 迁移计划（确认后才实施）

建议分 6 个阶段，每阶段可独立回滚。所有阶段都不改 Runtime / DB / Adapter / 业务逻辑。

| 阶段 | 内容 | 交付 | 预估 |
| --- | --- | --- | --- |
| P0 | tokens、QSS builder、组件画廊、feature flag | `AW_UI_V2` 可开关，旧界面不变 | 2–3 天 |
| P1 | AppShell + rail + Agent 列表 + 聊天 + 工具卡 + Inspector | 主工作台可用 | 5–6 天 |
| P2 | New Agent + Settings / Connections + 中文按钮 | 创建路径统一 | 3–4 天 |
| P3 | 独立窗口 + 多 thread | Focus window 可用 | 2–3 天 |
| P4 | Topology 只读 + Node Inspector + Delivery 时间线 | 拓扑可看 | 4–5 天 |
| P5 | Supervision + Tasks + Memory | 管理页统一 | 3–4 天 |
| P6 | 视觉/键盘/DPI/回归 QA | 验收包 | 2–3 天 |

单人估算：**约 21–28 个工作日**（不含拓扑连线编辑、浅色主题精修）。如果只做 P0–P3（工作台 + 创建 + 独立窗口），约 12–16 个工作日。

实施约束：

- 每个阶段合并前必须跑现有测试；UI 改动不得改变任何 API/DB 契约。
- 旧界面保留 feature flag，至少保留一个版本周期。
- 不在 UI 重构 PR 里夹带业务功能。
- 不引入新的 UI 框架（不做 WebView 套壳、不引入 Qt Quick 重写）。

---

## 10. 验收标准

### 10.1 视觉

- 6 屏在 1600×1000 下无溢出、无截断、无 1px 错位。
- 125% / 150% DPI 下，文字不糊、控件不重叠、Inspector 不挤出窗口。
- 全局无 Qt 默认表头、默认滚动条、默认下拉箭头、英文 `OK/Cancel`。
- 除 `theme.py` / tokens 外，UI 源码中不出现硬编码 hex。
- 所有状态色只来自 `signal-*`；lime 不用于大面积背景。

### 10.2 交互

- Tab 顺序完整；focus ring 在暗色下可见（lime 45% + 3px 外圈）。
- `Ctrl+K` 命令面板可用；`Ctrl+1..6` 切页；`F2` 重命名；`Ctrl+Shift+N` 新建 Agent。
- 创建表单错误内联显示；Create 禁用时有原因。
- 工具卡可折叠；失败卡默认展开 stderr 前 3 行。
- 独立窗口关闭不停止 task；重复打开同一 Agent 聚焦已有窗口。
- 拓扑可缩放、平移、选中节点/边；v1 不要求拖拽连线。

### 10.3 可访问性

- 正文对比度 ≥ 4.5:1；muted 文字 ≥ 3:1（仅辅助信息）。
- 不用颜色作为唯一状态表达：状态点 + 文案 + pill 同时存在。
- 动效可关闭；`prefers-reduced-motion` 或设置项关闭后，活跃边不再流动。

### 10.4 性能与回归

- 启动时间增加 < 100ms；主窗口常驻内存增加 < 30MB。
- 200 条消息的 thread 滚动不掉帧；100 节点拓扑平移不卡顿。
- 现有 pytest / 验收脚本全部通过。
- Web / Native / API / A2A 四条路线的创建、运行、停止、恢复路径不回归。

---

## 11. 风险与待确认项

### 11.1 风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 聊天区从 `QTextBrowser` 换成 widget 列表 | 长 thread 性能、复制/选择行为变化 | feature flag + 200 条懒加载 + 保留旧渲染器 |
| QGraphicsView 拓扑节点多 | 平移/缩放卡顿 | 节点数上限、视口裁剪、简化 minimap |
| 暗色优先 | 白天/投影环境可读性 | 保留 light tokens，Settings 可切 |
| 自定义标题栏 | 拖拽、最大化、高 DPI 异常 | 先保留系统边框；DWM 暗色标题栏作为可选 |
| 全局 QSS 影响旧对话框 | 旧页面短暂不一致 | 分阶段迁移，旧页面继续用旧 QSS 作用域 |
| 范围蔓延 | UI PR 夹带业务改动 | 明确“只改 UI”，每阶段验收清单 |

### 11.2 需要用户拍板

1. **暗色为主是否接受？** 是否保留浅色主题作为可选模式，还是 dark-only？
2. **lime `#C8F26B` 作为唯一信号色是否接受？** 如果觉得太亮，可换 `#B7E05A` 或 `#A8D94F`。
3. **三栏 + 右侧 Inspector 的密度是否合适？** 是否要把 Inspector 默认折叠，给对话更多宽度？
4. **统一 New Agent 的四路线卡是否符合预期？** 是否接受把 Web/Codex 账号收进 Settings → Connections？
5. **独立窗口是否采用 focus 模式（无全局 rail）？** 还是保留 rail？
6. **拓扑 v1 是否只读？** 还是第一版就要拖拽连线/编辑边？
7. **实施批次**：先做 P0–P3（工作台 + 创建 + 独立窗口），还是一次做到 P6？

### 11.3 本轮交付边界

- 已交付：设计说明、6 屏高保真原型、tokens.css、截图。
- 未交付：任何 `src/agent_workbench/ui` 源码修改、Runtime/DB/Adapter 改动、生产构建。
- 未单独出图：Tasks、Memory、Settings、Command Palette、Light theme。这些已在第 6.6 节定义结构，确认方向后可在 P2/P5 补高保真。

---

## 12. 确认清单

请逐项确认或直接回复“按方案实施”：

- [ ] 方向：Graphite Workbench（暗色、低饱和、单一 lime 信号色）
- [ ] 布局：64 rail + 292 Agent list + flexible chat + 320 Inspector
- [ ] 创建：统一 New Agent，四路线卡，账号收进 Settings
- [ ] 对话：内联工具卡，替换底部 5 列表格
- [ ] 独立窗口：focus 模式，一个窗口一个 Agent，多 thread
- [ ] 拓扑：n8n 式画布，v1 只读 / v1.1 可编辑（请选）
- [ ] 实施：先 P0–P3，还是一次到 P6（请选）

确认后，我会按阶段实施，并在每个阶段给出可运行截图和回归结果；不会未经确认直接大规模修改 UI 源码。
