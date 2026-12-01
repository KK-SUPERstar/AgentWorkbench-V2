# Flutter → Web 功能对照表（迁移基线）

> 状态图例：`TODO` 未开始 / `WIP` 开发中 / `DONE` 已实现待验收 / `VERIFIED` 已有真实证据 / `N/A` 明确不迁移（附替代方案）。
> 「Flutter 源」= `frontend/lib/...`；「Web 目标」= `web/src/...`；「API/事件」只列关键项。

## A. 外壳与导航

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| A01 | 左侧图标导航 7 页（工作台/拓扑/任务/监督/记忆/群组/设置）+ 品牌 | ui/shell.dart | app/shell/SideRail.tsx | — | TODO |
| A02 | 会话侧栏：搜索、过滤 all/running/attention、上下文菜单（订阅/监督/核验/记忆/归档/删除） | ui/shell.dart | features/sessions/SessionSidebar.tsx | GET /sessions；POST /sessions/{id}/archive；DELETE /sessions/{id}?memory_mode= | TODO |
| A03 | 顶栏：运行中计数、后端/WS 状态、主题切换、新建会话、Inspector 开关 | ui/shell.dart | app/shell/TopBar.tsx | GET /system/health | TODO |
| A04 | 可调宽侧栏（持久化 220–420）与 Inspector（260–520） | ui/shell.dart | app/shell/ResizeHandle.tsx | PUT /settings/sidebar_width 等 | TODO |
| A05 | 键盘快捷键：Ctrl+1..7 切页、Ctrl+K 命令面板、Ctrl+Shift+I Inspector | ui/shell.dart | app/hotkeys.ts | — | TODO |
| A06 | 命令面板（会话/群组/任务/页面/动作） | dialogs/command_palette.dart | features/command palette | 复用列表接口 | TODO |
| A07 | 独立会话标签页（多标签切换、关闭、未读点） | 无（Flutter 单页） | app/shell/SessionTabs.tsx | — | TODO（Web 增强） |
| A08 | 独立窗口 → 浏览器多窗口 `/s/:id` | windows/session_window.dart | 路由 + `window.open` | — | TODO |
| A09 | 托盘（关闭隐藏/双击恢复/退出） | windows/runner/tray_icon.cpp | — | — | N/A（浏览器无托盘；后台由服务进程承担） |
| A10 | 中/英切换、主题（system/dark/light）、字号缩放 | ui/theme.dart、font_scaler.dart | stores/preferences.ts、ThemeProvider | PUT /settings/theme|language|font_scale | TODO |
| A11 | 降级横幅（后端失联/WS 断开）+ 重试 | ui/shell.dart | app/shell/ConnectionBanner.tsx | GET /system/health | TODO |

## B. 工作台 / 会话流

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| B01 | 会话上下文头（状态/模型/工作区/连接/订阅 badge） | pages/workbench_page.dart | features/workbench/SessionHeader.tsx | GET /sessions/{id}/context | TODO |
| B02 | 消息时间线（用户气泡/Agent 卡/时间/Markdown/复制） | workbench/message_timeline.dart、markdown_text.dart | features/workbench/Timeline.tsx、Markdown.tsx | GET /conversations/direct:{sid}/messages | TODO |
| B03 | 虚拟滚动 + 粘底 80px + 向上翻阅不强制滚动 + 回到最新 | pages/workbench_page.dart | features/workbench/Timeline.tsx | — | TODO |
| B04 | 顶部游标分页（before 游标、has_more、加载行） | message_timeline.dart | features/workbench/useTimeline.ts | GET /conversations/{id}/messages?before= | TODO |
| B05 | 流式增量（turn_started/assistant_delta/done/interrupted） | core/live_turn.dart、app_store.dart | stores/live.ts + dispatcher | WS turn_*、assistant_* | TODO |
| B06 | 工具调用内联折叠卡（args/输出/耗时/状态，失败展开） | workbench/tool_card.dart | features/workbench/ToolCard.tsx | WS tool_call/tool_result；GET /sessions/{id}/tool-calls | TODO |
| B07 | 错误卡（中文解释/原始错误/trace/重试/继续/诊断） | workbench/error_card.dart | features/workbench/ErrorCard.tsx | POST /sessions/{id}/retry|continue；GET /sessions/{id}/errors | TODO |
| B08 | Composer：Enter 发送 / Shift+Enter 换行 / 1–8 行自适应 / 运行中变停止 | workbench/chat_composer.dart | features/workbench/Composer.tsx | POST /conversations/direct:{sid}/messages；POST /sessions/{id}/stop | TODO |
| B09 | @提及成员（群组模式）、附件菜单（文件/图片/文件夹/剪贴板/工作区文件/历史会话/成果/URL） | workbench/mention_picker.dart、attachment_ref.dart | features/workbench/MentionPicker.tsx、AttachmentMenu.tsx | 纯前端引用（契约 AttachmentRef） | TODO |
| B10 | RuntimeMetricsBar（turn/step/token/缓存，不可用显示 —） | workbench/runtime_metrics_bar.dart | features/workbench/MetricsBar.tsx | GET /sessions/{id}/metrics | TODO |
| B11 | Inspector：权限授权/撤销、任务进度与暂停恢复停止、信号、协作、订阅状态 | workbench/inspector.dart | features/workbench/Inspector.tsx | /sessions/{id}/context|permissions|signals|collaborations；/tasks/{id}/pause|resume|stop | TODO |
| B12 | 工作区未绑定提示 → 目录选择器 | app_store.workspacePrompt | features/workbench/WorkspacePrompt.tsx | WS workspace_required；POST /sessions/{id}/workspace | TODO |
| B13 | 工作区索引状态 chip + 重复读取建议 | app_store.indexFor/readAdviceFor | features/workbench/IndexChip.tsx | WS harness_index_*；GET /harness/index/{sid} | TODO |
| B14 | 消息详情（统一消息 + 投递）+ 失败重试 | dialogs? messages API | features/workbench/MessageDetail.tsx | GET /messages/{id}；GET /messages/{id}/deliveries；POST /messages/{id}/retry | TODO |
| B15 | 执行事件合并进时间线（file_change/test_result/turn） | message_timeline.dart | Timeline 事件项 | GET /sessions/{id}/events | TODO |

## C. 群组（多 Agent）

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| C01 | 群组列表/创建（名称/目标/成员/角色/工作区/轮次） | pages/groups_page.dart | features/groups/GroupsPage.tsx、CreateGroupDialog | GET|POST /groups | TODO |
| C02 | 成员管理（增删/发言顺序/角色） | groups_page.dart | features/groups/MembersPanel.tsx | POST|DELETE /groups/{id}/members；POST /groups/{id}/speak-order | TODO |
| C03 | 起/停/暂停/恢复/归档/删除 | groups_page.dart | features/groups/GroupActions.tsx | POST /groups/{id}/start|pause|resume|stop|archive；DELETE /groups/{id} | TODO |
| C04 | 群聊消息流（统一消息 DTO、markdown、状态徽标） | groups_page.dart | features/groups/GroupChat.tsx | GET /conversations/group:{gid}/messages | TODO |
| C05 | 发言：sender=群内 user 成员、@mention、safe/interrupt 插话反馈 | app_store.sendGroupMessage | features/groups/GroupComposer.tsx | POST /groups/{id}/messages | TODO |
| C06 | 轮次/验收/重试/结束视图（round_completed/task_completed） | groups_page.dart | features/groups/RoundFeed.tsx | WS group.*；GET /groups/{id}/progress | TODO |
| C07 | 群组工作区绑定 | groups_page.dart | GroupSettings | POST /groups/{id}/workspace | TODO |

## D. 拓扑 / 协作

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| D01 | 节点画布（会话卡片、状态、路由、工作区） | topology/topology_canvas.dart | features/topology/TopologyCanvas.tsx（React Flow） | GET /sessions | TODO |
| D02 | 协作边（有向、活跃、选中、删除/新增） | topology_page.dart | features/topology/edges | GET /collaborations/{id}/edges；POST /collaborations | TODO |
| D03 | 平移/缩放/适配/径向布局/位置持久化 | topology_page.dart | features/topology/layout.ts | GET|PUT /settings/topology.layout | TODO |
| D04 | 协作生命周期（创建/暂停/恢复/停止/完结） | dialogs/collaboration_dialog.dart | features/topology/CollaborationPanel.tsx | POST /collaborations… | TODO |
| D05 | 节点详情（信号/协作/记忆入口/打开会话） | topology_page.dart | features/topology/NodeInspector.tsx | GET /sessions/{id}/signals|collaborations | TODO |

## E. 任务 / 恢复 / 核验

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| E01 | 任务统计卡与列表（状态/运行中/暂停/预算告警） | pages/tasks_page.dart | features/tasks/TasksPage.tsx | GET /tasks | TODO |
| E02 | 任务详情（目标/参与会话/用量/预算条/轮次/投递/预算事件） | tasks_page.dart | features/tasks/TaskDetail.tsx | GET /tasks/{id}/budget|sessions|usage|turns|deliveries|budget-events | TODO |
| E03 | 暂停/恢复/取消（预算恢复：追加 %/解除限制/结束） | tasks_page.dart、task_dialogs | features/tasks/TaskActions.tsx | POST /tasks/{id}/pause|resume{budget_action,budget_percent}|cancel | TODO |
| E04 | 恢复中心：uncertain 投递、动作、外部副作用、人工裁决 | tasks_page.dart | features/tasks/RecoveryPanel.tsx | GET /tasks-recovery|/recovery/uncertain|/{did}/actions|effects；POST /recovery/{did}/resolve | TODO |
| E05 | turn 核验 pending/resolve | tasks_page.dart | features/tasks/VerificationPanel.tsx | GET /verifications/pending；POST /verifications/{turnId}/resolve | TODO |

## F. 监督

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| F01 | 监督器列表 + 告警流 + 7 天趋势 | pages/supervision_page.dart | features/supervision/SupervisionPage.tsx | GET /supervisors；GET /supervisors/alerts/all | TODO |
| F02 | 创建/编辑/删除监督器（规则/阈值/目标/自动暂停/模型） | supervision_page.dart | features/supervision/SupervisorDialog.tsx | POST|PATCH|DELETE /supervisors | TODO |
| F03 | 摘要 digest 与提问 | supervision_page.dart | features/supervision/DigestPanel.tsx | GET /supervisors/{id}/digest；POST /supervisors/sessions/{sid}/supervisor/question | TODO |
| F04 | 告警跳转会话/删除归档 | 新增（main 近期） | SupervisionPage | 复用会话路由 | TODO |

## G. 记忆中心

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| G01 | 空间列表/创建/归档/详情 | pages/memory_page.dart | features/memory/SpacesTab.tsx | GET|POST /memory/spaces；POST /memory/spaces/{id}/archive | TODO |
| G02 | 条目浏览/搜索/新建/编辑/软删/恢复/硬删 | memory_page.dart | features/memory/EntriesTab.tsx | GET|POST /memory/entries；DELETE ?hard=；POST /entries/{id}/restore | TODO |
| G03 | 授权管理（grant/revoke/prune） | memory_page.dart | features/memory/GrantsTab.tsx | /memory/grants | TODO |
| G04 | 审计日志 | memory_page.dart | features/memory/AuditTab.tsx | GET /memory/audit | TODO |
| G05 | 记忆设置 | memory_page.dart | features/memory/SettingsTab.tsx | GET|PATCH /memory/settings | TODO |
| G06 | workgroup 成员、继承、MEMORY.md 文件、归档导入 | memory_page.dart、memory_file_dialog | features/memory/* | /memory/spaces/{id}/members|inherit；/memory/files；/memory/archives | TODO |

## H. 配置 / 账号 / 诊断

| ID | 功能 | Flutter 源 | Web 目标 | API/事件 | 状态 |
|---|---|---|---|---|---|
| H01 | 新建会话（四路线 pydantic_ai/web_playwright/codex/a2a 禁用；模型/Agent/工作区/提示词/记忆） | dialogs/new_session_dialog.dart | features/sessions/NewSessionDialog.tsx | GET /models/api；POST /sessions；POST /models/ensure/{route} | TODO |
| H02 | 模型管理（CRUD/启用/Key 留空保留/探测） | dialogs/model_dialog.dart | features/models/ModelsDialog.tsx | /models、/models/probe | TODO |
| H03 | Web 账号池（增删/占用） | dialogs/accounts_dialog.dart | features/accounts/WebAccountsDialog.tsx | /web-accounts | TODO |
| H04 | Codex 账号（状态/登录 device code/logout） | accounts_dialog.dart | features/accounts/CodexAccountsDialog.tsx | /codex/accounts* | TODO |
| H05 | AgentProfile CRUD/归档/恢复 | dialogs/agent_dialog.dart | features/agents/AgentsDialog.tsx | /agents | TODO |
| H06 | 会话信息/诊断（事件/错误/pending/工具/信号/budget/usage） | dialogs/session_info_dialog、session_diagnostics_dialog | features/sessions/SessionInfoDialog.tsx、DiagnosticsDialog.tsx | /sessions/{id}/events|errors|pending|tool-calls|signals；/harness/budget|usage | TODO |
| H07 | 系统诊断（info/stats/crash/logs） | dialogs/system_diagnostics_dialog.dart | features/diagnostics/SystemDiagnostics.tsx | /system/info|stats|crash|logs | TODO |
| H08 | Trace 日志回跳 | dialogs/trace_logs_dialog.dart | features/diagnostics/TraceLogsDialog.tsx | GET /system/logs/trace/{id} | TODO |
| H09 | 订阅管理（列表/状态/创建/启停/删除/收件箱） | dialogs/subscription_dialog.dart | features/sessions/SubscriptionsDialog.tsx | /sessions/{id}/subscriptions|inbox；PATCH|DELETE /subscriptions/{id} | TODO |
| H10 | 设置：外观/运行时/Harness 守卫/引擎设置/工具能力 | pages/settings_page.dart | features/settings/SettingsPage.tsx | /settings*；/harness/* | TODO |

## I. 平台能力

| ID | 功能 | Flutter 源 | Web 目标 | 状态 |
|---|---|---|---|---|
| I01 | 后端进程管理（启动/健康/重启/退出） | core/backend_supervisor.dart | 由 `python -m agent_workbench.web` 承担；前端只做健康检查与重连 | TODO |
| I02 | 一键启动/自动开浏览器/端口冲突/后台运行 | 无（Flutter 进程内） | src/agent_workbench/web.py + scripts | TODO |
| I03 | 七类日志与 trace 关联 | frontend_log.dart | 浏览器 console + trace 头；后端日志不变 | TODO |
| I04 | 启动闪屏/首屏骨架 | boot_splash.dart | AppBootScreen | TODO |
| I05 | 前端日志上报 | frontend_log.dart | N/A（浏览器端不写用户磁盘；用 trace_id 关联后端日志） | N/A |
| I06 | `--page/--capture/--probe` 测试钩子 | main.dart | Playwright 截图与 DOM 断言替代 | N/A |
