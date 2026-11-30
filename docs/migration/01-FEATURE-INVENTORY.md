# 01 · 原有功能清单（迁移基线，逐项核对）

> 状态图例：`—` 未开始 / `WIP` 开发中 / `✅` 已迁移并有真实证据 / `N/A` 明确不迁移（需说明）/ `DEFERRED` 延期交付（已实现但默认禁用，不计入本次 r11 门槛，需注明原因与开关）。
> 「源」= 现有 PySide6 实现位置；「目标」= Flutter 实现位置；「API」= 对应 REST/WS 端点。

## A. 后端领域能力（必须 100% 保留，只加传输层）

| ID | 能力 | 源（Python） | API | 状态 |
|---|---|---|---|---|
| A01 | 模型配置 CRUD、启用/停用、API Key 加密存储 | `application/service.py#list_models/save_model/delete_model` | `/models` | — |
| A02 | 模型连通性探测（真实请求） | `#probe_model` | `POST /models/probe` | — |
| A03 | AgentProfile CRUD、归档/恢复、搜索 | `#create_agent/update_agent/archive_agent` | `/agents` | — |
| A04 | Web 账号池（增删、占用检查） | `#list_web_accounts/create_web_account` | `/web-accounts` | — |
| A05 | Codex 账号（登录态、可用性） | `application/codex_accounts.py` | `/codex/accounts` | — |
| A06 | 会话创建（四条路线、模型/Agent/工作目录/系统提示） | `#create_session` | `POST /sessions` | — |
| A07 | 会话更新、工作目录切换、权限授予/撤销 | `#update_session/set_session_workspace/authorize_session_permission` | `/sessions/{id}` … | — |
| A08 | 会话归档/恢复/删除（含级联与记忆归档） | `#archive_session/unarchive_session/delete_session` | `/sessions/{id}/archive` … | — |
| A09 | 发送消息、停止会话 | `#send_message/stop_session` | `POST /sessions/{id}/messages`、`/stop` | — |
| A10 | 消息/工具调用/执行事件查询（分页） | `#messages/tool_calls/execution_events` | `/sessions/{id}/messages` … | — |
| A11 | 订阅（创建/列表/启停/删除/状态/收件箱） | `#create_subscription/...` | `/sessions/{id}/subscriptions` | — |
| A12 | 协作（启动/暂停/恢复/结束/列表/peer signals） | `#start_collaboration/...` | `/collaborations` | — |
| A13 | Task（创建/查询/暂停/恢复/取消/预算/恢复动作） | `#create_task/...` | `/tasks` | — |
| A14 | 不确定投递处置（接受/放弃/重排） | `#resolve_uncertain_delivery` | `/recovery/...` | — |
| A15 | turn 核验（pending/resolve） | `#pending_turn_verifications/resolve_turn_verification` | `/verifications` | — |
| A16 | Supervisor（CRUD/告警/摘要/提问） | `#create_supervisor/...` | `/supervisors` | — |
| A17 | 记忆：空间/条目/授权/审计/归档/继承/搜索 | `#list_memory_spaces/...`（约 30 方法） | `/memory/...` | — |
| A18 | 记忆设置（auto_record 等） | `#memory_settings/update_memory_settings` | `/memory/settings` | — |
| A19 | Harness 预算/用量/守卫事件/设置 | `#harness_budget_summary/...` | `/harness/...` | — |
| A20 | 设置键值（主题/语言等） | `#get_setting/set_setting` | `/settings` | — |
| A21 | turn 错误记录与最新错误 | `#list_turn_errors/latest_turn_error` | `/sessions/{id}/errors` | — |
| A22 | 事件流（RuntimeEvent 全量） | `runtime/events.py#EventBus` | `WS /events` | — |

## B. 前端功能（PySide6 → Flutter）

### B1 外壳与导航

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B1-01 | 左侧图标导航栏 6 页（工作台/拓扑/任务/监督/记忆/设置）+ 品牌位 | `main_window_v2.py#_build_rail` | `frontend/lib/ui/shell.dart` | ✅ |
| B1-02 | 顶部栏：面包屑、搜索（命令面板入口）、运行中计数、本机标识、侧栏/Inspector/主题切换、新建会话 | `#TopBar` | `frontend/lib/ui/shell.dart` | ✅ |
| B1-03 | 会话侧栏：标题+计数、配置库入口、搜索、过滤（全部/运行中/需关注）、列表项（状态/进度/路由徽标）、右键菜单 | `#_build_sidebar`、`components.py#AgentListDelegate` | `frontend/lib/ui/shell.dart` | ✅ |
| B1-04 | 布局持久化（侧栏/Inspector 宽度、显隐） | `#_save_layout/_restore_layout` | `frontend/lib/ui/shell.dart` | ✅ |
| B1-05 | 明/暗主题切换（设计令牌、随系统） | `ui/design.py`、`ui/theme.py` | `frontend/lib/ui/theme.dart` | ✅ |
| B1-06 | 中/英双语切换（`t()`） | `ui/i18n.py` | `frontend/lib/core/app_store.dart` | ✅ |
| B1-07 | 托盘：关闭隐藏、双击恢复、退出菜单 | `#_build_tray/#_tray_activated` | `frontend/windows/runner/tray_icon.cpp`（Win32 自研） | ✅ |
| B1-08 | 快捷键（新建/搜索/切页等） | `#_install_shortcuts` | `frontend/lib/ui/shell.dart` | ✅ |
| B1-09 | 命令面板（会话/任务/命令跳转） | `dialogs_v2.py#CommandPalette` | `frontend/lib/ui/dialogs/command_palette.dart` | ✅ |
| B1-10 | 启动闪屏 + 启动探针 | `app.py` | `frontend/lib/ui/boot_splash.dart` | ✅ |

### B2 工作台（聊天）

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B2-01 | 线程头：会话标题、元信息、Peer 状态、连接/订阅/在线三个 Pill | `#WorkbenchPage` | `frontend/lib/ui/pages/workbench_page.dart` | ✅ |
| B2-02 | 消息流：用户/助手气泡、Markdown、复制、继续按钮 | `components.py#ChatView/MessageWidget` | `frontend/lib/ui/workbench/markdown_text.dart` | ✅ |
| B2-03 | 流式增量渲染（text_delta 累积） | `#update_stream` | `frontend/lib/core/live_turn.dart` | ✅ |
| B2-04 | 工具调用卡（名称/参数/输出/耗时/状态/折叠） | `#ToolCard` | `frontend/lib/ui/workbench/tool_card.dart` | ✅ |
| B2-05 | 错误卡（中文解释/原始错误/诊断/重试倒计时/恢复动作/查看 turn/查看日志/复制） | `#ErrorCard`（约 540 行） | `frontend/lib/ui/workbench/error_card.dart` | ✅ |
| B2-06 | 执行状态栏（状态/进度/计时/脉冲动画/点击打开 Inspector） | `execution_status_bar.py` | `frontend/lib/ui/workbench/status_bar.dart` | ✅ |
| B2-07 | Composer：输入、Enter 发送、Shift+Enter 换行、停止/发送切换、工作目录、项目菜单、权限菜单、记忆状态 chip 与菜单（授权/继承/中心/设置） | `#Composer`（约 430 行） | `frontend/lib/ui/workbench/composer.dart` | ✅ |
| B2-08 | Inspector（会话信息/权限授权列表/任务与预算进度/暂停/停止） | `#RunInspector` | `frontend/lib/ui/workbench/inspector.dart` | ✅ |
| B2-09 | 滚动锚定（贴底跟随、用户上滑不打断） | `#_range_changed/_position_changed` | `frontend/lib/ui/pages/workbench_page.dart` | ✅ |

### B3 拓扑页

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B3-01 | 节点绘制（名称/路由/状态/进度/协作数/信号） | `topology_v2.py#AgentNode` | `frontend/lib/ui/topology/topology_canvas.dart` | ✅ |
| B3-02 | 有向边绘制（箭头、悬停、选中、删除） | `#TopologyEdge` | `frontend/lib/ui/topology/topology_canvas.dart` | ✅ |
| B3-03 | 画布：平移/缩放/自适应/自动布局/位置保存 | `#TopologyView` | `frontend/lib/ui/topology/topology_canvas.dart` | ✅ |
| B3-04 | 连线模式（点选源→目标建边） | `#set_connect_mode/register_connect_click` | `frontend/lib/ui/pages/topology_page.dart` | ✅ |
| B3-05 | 右侧详情：节点信息、边界编辑、记忆摘要与入口 | `#show_node/_render_memory_panel` | `frontend/lib/ui/pages/topology_page.dart` | ✅ |
| B3-06 | 协作图构建器入口 | `collaboration_builder_dialog.py` | `frontend/lib/ui/dialogs/collaboration_dialog.dart` | ✅ |
| B3-07 | 事件驱动节点状态更新 | `#update_event` | `frontend/lib/ui/pages/topology_page.dart` | ✅ |

### B4 任务页

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B4-01 | 统计卡（任务数/运行中/暂停/预算告警） | `pages_v2.py#StatCard` | `frontend/lib/ui/pages/tasks_page.dart` | ✅ |
| B4-02 | 任务列表 + 详情（目标/状态/参与会话/用量/预算条） | `#TasksPage` | `frontend/lib/ui/pages/tasks_page.dart` | ✅ |
| B4-03 | 暂停/恢复/取消任务；预算恢复对话（追加百分比） | `#_pause/_resume/_cancel`、`task_dialogs.py#BudgetRecoveryDialog` | `frontend/lib/ui/pages/tasks_page.dart` | ✅ |
| B4-04 | Spark 柱状用量图 | `#SparkBars` | `frontend/lib/ui/spark_bars.dart` | ✅ |
| B4-05 | 任务管理对话框（列表/筛选/详情/操作） | `task_dialogs.py#TaskManagerDialog` | `frontend/lib/ui/pages/tasks_page.dart` | ✅ |
| B4-06 | 恢复对话框（uncertain 投递/核验/外部副作用） | `task_dialogs.py#RecoveryDialog` | `frontend/lib/ui/pages/tasks_page.dart` | ✅ |

### B5 监督页

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B5-01 | 监督器列表 + 告警流 + 摘要生成 | `pages_v2.py#SupervisionPage` | `frontend/lib/ui/pages/supervision_page.dart` | ✅ |
| B5-02 | 监督器编辑（规则/阈值/目标会话/自动暂停） | `supervisor_dialog.py#SupervisorEditDialog` | `frontend/lib/ui/pages/supervision_page.dart` | ✅ |
| B5-03 | 监督器管理对话框（列表/增删/摘要/提问） | `supervisor_dialog.py#SupervisorDialog` | `frontend/lib/ui/pages/supervision_page.dart` | ✅ |

### B6 记忆中心

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B6-01 | 五个 Tab：空间浏览/归档/授权/审计/设置 | `memory_center.py#MemoryCenterPage` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-02 | 空间浏览器：空间列表、条目列表、详情、新建/编辑/软删、批量继承、归档空间、移除成员 | `#SpaceBrowser` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-03 | 归档面板：已归档条目、恢复、硬删除 | `#ArchivePanel` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-04 | 授权面板：授权列表、状态、新建、撤销、清理过期 | `#GrantsPanel` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-05 | 审计面板：访问日志筛选与详情 | `#AuditPanel` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-06 | 记忆设置：自动记录开关、授权/审计入口 | `#MemorySettingsSection` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-07 | 条目编辑对话框（标题/正文/标签/可见性） | `#EntryEditDialog` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-08 | 授权对话框（会话×空间×权限×期限） | `#GrantDialog` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-09 | 继承对话框（源条目多选 + 预览） | `#InheritDialog` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |
| B6-10 | 事件驱动刷新 | `#on_event` | `frontend/lib/ui/pages/memory_page.dart` | ✅ |

### B7 设置页

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B7-01 | 主题、语言、记忆设置、Harness 守卫设置 | `pages_v2.py#SettingsPage` | `frontend/lib/ui/pages/settings_page.dart` | ✅ |
| B7-02 | 模型管理入口（列表/新增/编辑/删除/探测） | `dialogs.py#ModelManagerDialog/ModelEditDialog` | `frontend/lib/ui/dialogs/model_dialog.dart` | ✅ |
| B7-03 | Web 账号入口 | `web_account_dialog.py` | `frontend/lib/ui/dialogs/accounts_dialog.dart` | ✅ |
| B7-04 | Codex 账号入口 | `codex_account_dialog.py` | `frontend/lib/ui/dialogs/accounts_dialog.dart` | ✅ |
| B7-05 | 设置对话框（旧版聚合设置） | `dialogs_v2.py#SettingsDialog` | `frontend/lib/ui/pages/settings_page.dart` | ✅ |
| B7-06 | 语言切换广播 | `#_language_changed` | `frontend/lib/core/app_store.dart` | ✅ |

### B8 对话框与独立窗口

| ID | 功能 | 源 | 目标 | 状态 |
|---|---|---|---|---|
| B8-01 | 新建会话（四路线卡片 + 右侧表单：Agent/模型/工作目录/系统提示/Web 账号/Codex 账号） | `dialogs_v2.py#NewAgentDialog`（约 445 行） | `frontend/lib/ui/dialogs/new_session_dialog.dart` | ✅ |
| B8-02 | Agent 配置库（列表/编辑/归档/删除/工作目录） | `agent_config_dialog.py` | `frontend/lib/ui/dialogs/agent_dialog.dart` | ✅ |
| B8-03 | 协作构建器（多成员 + 有向边 + 模式） | `collaboration_builder_dialog.py` | `frontend/lib/ui/dialogs/collaboration_dialog.dart` | ✅ |
| B8-04 | 协作管理（列表/暂停/恢复/结束） | `collaboration_dialog.py` | `frontend/lib/ui/dialogs/collaboration_dialog.dart` | ✅ |
| B8-05 | 订阅管理（创建/启停/删除/收件箱） | `subscription_dialog.py` | `frontend/lib/ui/dialogs/subscription_dialog.dart` | ✅ |
| B8-06 | 记忆对话框（旧版单会话记忆编辑） | `memory_dialog.py` | `frontend/lib/ui/dialogs/memory_file_dialog.dart` | ✅ |
| B8-07 | 会话记忆归档对话框 | `session_memory_archive.py` | `frontend/lib/ui/dialogs/session_dialogs.dart` | ✅ |
| B8-08 | 删除会话确认（归档/彻底删除/保留记忆） | `#_prompt_delete_session` | `frontend/lib/ui/dialogs/session_dialogs.dart` | ✅ |
| B8-09 | 独立会话窗口（大窗会话，可多开） | `session_window.py`、`focus_window_v2.py` | `frontend/lib/windows/session_window.dart` + `frontend/windows/runner/session_window.cpp` | **DEFERRED**（延期交付，ISSUE-022；实现与开关保留、默认禁用） |
| B8-10 | 连接对话框（本机/远端连接信息） | `dialogs_v2.py#ConnectDialog` | `frontend/lib/ui/dialogs/accounts_dialog.dart` | ✅ |
| B8-11 | 工作目录必需提示 | `#_prompt_workspace_required` | `frontend/lib/ui/pages/workbench_page.dart` | ✅ |

### B9 交互细节（易漏项，单独列出）

| ID | 功能 | 源 | 状态 |
|---|---|---|---|
| B9-01 | 重试 turn / 继续新请求（错误卡动作） | `#_retry_turn/_continue_new_request` | ✅ |
| B9-02 | 错误卡 Retry-After 倒计时按钮 | `#_build_retry_after/_tick_retry_after` | ✅ |
| B9-03 | 会话"需关注"判定与徽标 | `#_update_running_count/_set_filter` | ✅ |
| B9-04 | 权限提示（写入/终端未授权时的 inline 提示） | `#_prompt_workspace_required`、Composer 权限菜单 | ✅ |
| B9-05 | 记忆 chip 文本（读授权摘要/降级说明） | `Composer#memory_status_text/_grant_summary` | ✅ |
| B9-06 | 会话上下文加载（模型/目录/权限/订阅/peer） | `#_load_context` | ✅ |
| B9-07 | 托盘提示仅一次 | `#_tray_hint_shown` | `frontend/windows/runner/tray_icon.cpp#ShowBalloonOnce` | ✅ |
| B9-08 | 主题切换后整窗重建 | `#_rebuild_for_theme` | ✅ |

## C. 日志与可观测（新增，非旧功能）

| ID | 内容 | 状态 |
|---|---|---|
| C1 | 通信日志：请求/响应、连接中断、超时、重连 | — |
| C2 | 进程日志：PID、启动、退出、心跳、崩溃 | — |
| C3 | Agent 日志：会话、任务、模型调用、执行状态 | — |
| C4 | 工具日志：调用参数、执行结果、耗时、错误 | — |
| C5 | 性能日志：CPU、内存、线程、句柄、队列积压 | — |
| C6 | 安全审计：权限变更、记忆访问、敏感操作 | — |
| C7 | 崩溃报告：异常堆栈、故障现场、最后执行位置 | — |
| C8 | 统一 Trace/Session/Task/Turn ID 关联与检索 | — |

## D. 统计

- 后端能力 22 项；前端功能 70 项（B1–B9）+ 日志 8 项。
- 完成度以本表状态为准，S7 逐条核对，任何 `—`/`WIP` 不得移除旧 GUI。

### S7d 核对结果（2026-12-01）

- 70 项功能：**69 通过 / 1 DEFERRED（B8-09）**（全表无 N/A 条目），全部可交付项已通过真实桌面验收。
- B8-09 于 2026-12-01 经用户决定转为延期交付：实现（`sessionWindowMain`、`SessionWindow`、`agent_workbench/windows` 通道、`AttachedBackendSupervisor`）与开关（`AW_SESSION_WINDOWS`）保留，默认 `supportsSessionWindows=false`，不计入 r11 门槛；原因见 `06-ISSUES.md#ISSUE-022`。
- 本轮转正：`B1-07`（托盘三项行为，`s7c/tray_result.json` ok=true）、`B9-07`（提示仅一次，phase2 `hint_not_repeated=true`）、`B2-02`（真实桌面 Markdown，`s7b3/capture/printwindow.png`）。
- `B8-09` 延期交付后仍保留完整实现与开关：第二引擎间歇 `0xC0000005`（ISSUE-022），默认构建 `supportsSessionWindows=false`、`openSession` 返回 `unsupported`，入口按钮自动隐藏；`AW_SESSION_WINDOWS=1` 可重新进入该路径复验。
