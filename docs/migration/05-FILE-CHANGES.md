# 05 · 文件变更记录

> 每次提交前更新。`新增`/`修改`/`删除`；路径相对仓库根。

## S0（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 修改 | `.gitignore` | 新增 `.tools/`（Flutter SDK 不入库） |
| 新增 | `docs/migration/00-PLAN.md` | 迁移总纲 |
| 新增 | `docs/migration/01-FEATURE-INVENTORY.md` | 原有功能清单（22 后端 + 68 前端 + 8 日志） |
| 新增 | `docs/migration/02-PROGRESS.md` | 开发进度 |
| 新增 | `docs/migration/03-ADR.md` | 架构决策 10 条 |
| 新增 | `docs/migration/04-API-CHANGES.md` | REST/WS 契约 |
| 新增 | `docs/migration/05-FILE-CHANGES.md` | 本文件 |
| 新增 | `docs/migration/06-ISSUES.md` | 问题修复记录 |
| 新增 | `docs/migration/07-TEST-ACCEPTANCE.md` | 测试与验收 |
| 新增 | `docs/migration/08-ROLLBACK.md` | 回滚记录 |
| 新增 | `docs/migration/MIGRATION-STATE.md` | 主 Agent 工作状态文档 |

仓库外（不入库）：`.tools/flutter`（Flutter SDK 3.50.1，3.3GB）、`.snapshots/pre-flutter-migration.bundle`（备份）。

## S1（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `src/agent_workbench/api/__init__.py` | 包入口（懒加载） |
| 新增 | `src/agent_workbench/api/server.py` | 后端进程入口与生命周期 |
| 新增 | `src/agent_workbench/api/app.py` | FastAPI 应用工厂、中间件、异常映射 |
| 新增 | `src/agent_workbench/api/state.py` | 运行时状态与 trace 索引 |
| 新增 | `src/agent_workbench/api/events.py` | EventBus→WebSocket 扇出 |
| 新增 | `src/agent_workbench/api/logging_setup.py` | 七类 JSONL 日志 + 关联 ID |
| 新增 | `src/agent_workbench/api/perf.py` | ctypes 性能采样 |
| 新增 | `src/agent_workbench/api/security.py` | Bearer token |
| 新增 | `src/agent_workbench/api/serializers.py` | dataclass/Row/Enum → JSON |
| 新增 | `src/agent_workbench/api/schemas.py` | 请求模型 |
| 新增 | `src/agent_workbench/api/deps.py` | 依赖注入 |
| 新增 | `src/agent_workbench/api/routers/*.py`（11 个） | 分域路由 |
| 新增 | `src/agent_workbench/server.py` | `python -m agent_workbench.server` 别名 |
| 修改 | `src/agent_workbench/runtime/events.py` | 新增 `set_trace_provider`（不改事件语义） |
| 新增 | `scripts/acceptance_api_s1.py` | S1 真实验收脚本 |

## S2（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `frontend/` | Flutter 工程（windows 平台），`build/`、`.dart_tool/` 由工程 `.gitignore` 排除 |
| 新增 | `frontend/lib/core/app_paths.dart` | 路径与解释器发现 |
| 新增 | `frontend/lib/core/backend_supervisor.dart` | 后端进程生命周期 |
| 新增 | `frontend/lib/core/api_client.dart` | REST + trace |
| 新增 | `frontend/lib/core/event_socket.dart` | WS 重连 |
| 新增 | `frontend/lib/core/app_store.dart` | 全局状态 |
| 新增 | `frontend/lib/core/frontend_log.dart` | 前端七类日志 |
| 新增 | `frontend/lib/core/models.dart` | 会话/模型/消息/工具/任务模型 |
| 新增 | `frontend/lib/ui/theme.dart` `widgets.dart` `shell.dart` | 令牌、组件、外壳 |
| 新增 | `frontend/lib/ui/pages/*.dart`（6 页） | 工作台/拓扑/任务/监督/记忆/设置 |
| 新增 | `frontend/lib/main.dart` | 应用入口 + `--selftest` |
| 新增 | `frontend/lib/smoke_probe.dart` | 最小渲染探针（诊断） |
| 修改 | `frontend/windows/runner/main.cpp` | 标题与窗口尺寸 |
| 新增 | `scripts/acceptance_ui_s2.ps1` | S2 生命周期验收 |
| 新增 | `scripts/acceptance_ui_capture.ps1` | 窗口截图验收 |
| 新增 | `scripts/diag_ui_tree.ps1` | 子窗口/尺寸诊断 |
| 新增 | `artifacts/migration/s2/` | 截图与结果 JSON 证据 |

## S3（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `frontend/lib/core/live_turn.dart` | 实时轮次/工具状态 |
| 修改 | `frontend/lib/core/app_store.dart` | 事件归约、流式状态、权限/目录/记忆动作、前端日志钩子 |
| 新增 | `frontend/lib/ui/workbench/tool_card.dart` | 工具调用卡 |
| 新增 | `frontend/lib/ui/workbench/error_card.dart` | 错误卡 + 日志对话框 |
| 新增 | `frontend/lib/ui/workbench/status_bar.dart` | 执行状态栏 |
| 新增 | `frontend/lib/ui/workbench/composer.dart` | 输入框与权限/目录/记忆入口 |
| 修改 | `frontend/lib/ui/pages/workbench_page.dart` | 组装消息流、流式气泡、工具卡、错误卡、状态栏 |
| 新增 | `scripts/fake_openai_stream.py` | 本地 OpenAI 兼容流式服务（验收用） |
| 新增 | `scripts/acceptance_api_s3.py` | 流式 + 工具链路验收 |
| 新增 | `scripts/acceptance_ui_s3.ps1` | 桌面端流式显示与生命周期验收 |
| 新增 | `artifacts/migration/s3/` | 截图与结果 JSON |

## S4（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `frontend/lib/ui/topology/topology_canvas.dart` | 交互式拓扑画布（平移/缩放/拖拽/有向边/连线/自动布局/布局编解码） |
| 修改 | `frontend/lib/ui/pages/topology_page.dart` | 真实协作/边数据、节点与协作详情、协作操作、连线建协作、布局持久化 |
| 修改 | `frontend/lib/core/api_client.dart` | 拓扑/任务/监督/记忆/守卫/设置 typed helpers |
| 修改 | `frontend/lib/ui/pages/tasks_page.dart` | 预算条、Turn/投递/事件、预算恢复三选一、恢复与核验页签 |
| 修改 | `frontend/lib/ui/pages/supervision_page.dart` | 监督器增改删、digest、告警过滤、提问 |
| 修改 | `frontend/lib/ui/pages/memory_page.dart` | 空间/条目/授权/继承/成员/审计/设置写路径 |
| 修改 | `frontend/lib/ui/pages/settings_page.dart` | 主题/语言落库、守卫策略、守卫事件、运行时设置编辑 |
| 修改 | `frontend/lib/main.dart` | `--page=N` 与 `--capture=<dir>` 验收钩子（RepaintBoundary 读回） |
| 修改 | `frontend/lib/ui/shell.dart` | `ui_ready.json` 增加 `page` |
| 新增 | `scripts/acceptance_ui_s4.ps1` | 五页真实桌面验收（数据准备 + 渲染捕获 + 断言） |
| 新增 | `scripts/diag_s4_capture.ps1` | 截图/捕获诊断 |
| 新增 | `artifacts/migration/s4/` | 五页 PNG、结果 JSON、诊断证据 |
| 修改 | `src/agent_workbench/api/routers/collab.py` | 新增 `GET /collaborations/{id}/edges` |

## S5（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `frontend/lib/ui/dialogs/model_dialog.dart` | 模型管理（列表/详情/新建/编辑/探测/启停/删除） |
| 新增 | `frontend/lib/ui/dialogs/agent_dialog.dart` | Agent 配置库（列表/详情/新建/编辑/归档/删除） |
| 新增 | `frontend/lib/ui/dialogs/new_session_dialog.dart` | 新建会话四路线（API/Web/Native/A2A）+ 权限与记忆选项 |
| 新增 | `frontend/lib/ui/dialogs/collaboration_dialog.dart` | 协作 Builder（成员/发起配对/模式/方向/投递/预算/初始任务/有向边） |
| 新增 | `frontend/lib/ui/dialogs/subscription_dialog.dart` | 会话订阅与监听（触发模式/事件范围/来源/批量与限流参数/收件箱） |
| 新增 | `frontend/lib/ui/dialogs/accounts_dialog.dart` | 账号（Web 账号 CRUD + Codex 账号状态/登录/登出） |
| 新增 | `frontend/lib/ui/dialogs/session_dialogs.dart` | 会话相关确认框（删除会话记忆模式、记忆归档、人工核验） |
| 修改 | `frontend/lib/ui/shell.dart` | 对话框入口接线（新建会话、配置库、会话右键菜单、`--dialog=` 验收钩子） |
| 修改 | `frontend/lib/ui/pages/settings_page.dart` | 管理模型 / Agent 库 / 管理 Web 账号 / Codex 账号入口 |
| 修改 | `frontend/lib/ui/pages/topology_page.dart` | 连线建立协作改走 CollaborationBuilderDialog |
| 修改 | `frontend/lib/main.dart` | `--dialog=<name>` 初始对话框钩子 |
| 修改 | `src/agent_workbench/api/routers/memory.py` | 新增归档记忆列表/导入/永久删除端点 |
| 修改 | `scripts/fake_openai_stream.py` | 支持 `probe_echo` 工具调用与非法 model_id 404（供模型探测验收） |
| 新增 | `scripts/acceptance_ui_s5.ps1` | 8 个对话框真实启动 + 渲染捕获 + REST 写路径断言 |
| 新增 | `artifacts/migration/s5/` | 8 个对话框 PNG、`s5_ui_result.json` |

## S6（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 修改 | `src/agent_workbench/api/events.py` | 执行事件镜像到 agent/tool 日志（turn/model/tool，含参数、耗时、错误） |
| 修改 | `src/agent_workbench/api/app.py` | 中间件新增 `comm.request` 行 |
| 修改 | `src/agent_workbench/api/logging_setup.py` | `tail()` 合并 `<cat>.log` 与 `<cat>.ui.log` 并按时间排序 |
| 修改 | `frontend/lib/core/frontend_log.dart` | 写 `<cat>.ui.log`；新增 `lastAction` 供崩溃报告定位最后执行位置 |
| 修改 | `frontend/lib/core/api_client.dart` | http_request/response/error/timeout 日志（耗时、状态、trace） |
| 修改 | `frontend/lib/core/event_socket.dart` | ws_connecting/open/error/closed/timeout/reconnect/close_requested 日志 |
| 修改 | `frontend/lib/core/backend_supervisor.dart` | backend_spawn/ready/exit/degraded/stop 日志 |
| 修改 | `frontend/lib/main.dart` | `ui_perf` 定时采样、`ui_exit`、`--crash-test` 崩溃注入 |
| 新增 | `scripts/acceptance_logs_s6.py` | 后端七类日志与 trace 关联验收 |
| 新增 | `scripts/acceptance_ui_s6.py` | 前端日志/崩溃报告/跨进程 trace 验收 |
| 新增 | `artifacts/migration/s6/` | 两份结果 JSON |

## S7a（2026-12-01，外壳基础设施；S7 未完成）

| 类型 | 路径 | 说明 |
|---|---|---|
| 修改 | `frontend/lib/core/app_store.dart` | 语言模式 + `t()`、主题三态、侧栏/Inspector 尺寸与显隐、`loadPreferences`/`saveLayout` 持久化 |
| 修改 | `frontend/lib/main.dart` | 主题由 store 驱动（system/dark/light）、`--probe=` 钩子、capture 不再强依赖会话 |
| 修改 | `frontend/lib/ui/shell.dart` | `t()` 文案（外壳/顶栏/侧栏）、Ctrl+K/Shift+N/Shift+I/1..6、命令面板入口、Inspector 面板、侧栏拖拽持久化、`ui_probe.json` |
| 新增 | `frontend/lib/ui/dialogs/command_palette.dart` | 命令面板（页面/会话/对话框跳转） |
| 新增 | `frontend/lib/ui/workbench/inspector.dart` | 会话/任务预算/权限/订阅/记忆面板 + 任务暂停恢复停止 |
| 修改 | `src/agent_workbench/api/routers/settings.py` | `setting_changed` 审计补 `value` |
| 新增 | `scripts/acceptance_ui_s7a.py` | 五个 probe 的真实 UI 验收 |
| 新增 | `artifacts/migration/s7a/` | 5 张渲染图 + `s7a_result.json` |

## S7b（2026-12-01，功能补齐与验收）

新增：

- `frontend/lib/ui/spark_bars.dart`：监督页近 7 日告警柱状图（替代 `#SparkBars`）。
- `frontend/lib/ui/dialogs/memory_file_dialog.dart`：MEMORY.md 读取/保存/删除（替代 `memory_dialog.py`）。
- `frontend/lib/ui/boot_splash.dart`：启动闪屏（替代 `app.py` splash，`api` 就绪即消失）。
- `scripts/acceptance_memory_s7b.py`、`scripts/acceptance_ui_s7b.py`：S7b 数据层与桌面层验收。

修改：

- `frontend/lib/core/app_store.dart`：`workspace_required` 事件登记与提示序号；`memoryFocusSpaceId` 聚焦跨页跳转。
- `frontend/lib/ui/pages/memory_page.dart`：条目详情弹窗、归档硬删除、审计按动作/会话筛选与详情、runtime 事件去抖刷新。
- `frontend/lib/ui/pages/workbench_page.dart`：工作目录必需提示（对话框回填并 `setWorkspace`）。
- `frontend/lib/ui/pages/topology_page.dart`：节点面板记忆摘要（会话/工作组/项目）与记忆中心入口。
- `frontend/lib/ui/pages/tasks_page.dart`：任务详情 Owner 与进度百分比。
- `frontend/lib/ui/pages/supervision_page.dart`：接入 `SparkBars`。
- `frontend/lib/ui/shell.dart`：会话菜单新增“记忆文件（MEMORY.md）…”；启动闪屏容器（`api==null` 时覆盖）。

## S7b2（2026-12-01，消息 Markdown 渲染与清单核对）

新增：

- `frontend/lib/ui/workbench/markdown_text.dart`：轻量 Markdown 渲染（标题/代码块/引用/列表/粗斜体/行内代码/链接，保留选区）。
- `frontend/test/markdown_text_test.dart`：块级与行内渲染的 widget 测试。
- `frontend/assets/app_icon.ico`：托盘图标资源（已登记资产，托盘接线待原生插件方案落地）。

修改：

- `frontend/lib/ui/pages/workbench_page.dart`：消息气泡与流式气泡改用 `MarkdownText`。
- `frontend/lib/ui/shell.dart`：修复 S7b 引入的启动闪屏容器括号错误（kernel 编译曾报 `Can't find ')'`）。
- `frontend/pubspec.yaml`：登记 `assets/app_icon.ico`；`tray_manager`/`window_manager` 依赖已回退（见 ISSUE-019）。
- `docs/migration/01-FEATURE-INVENTORY.md`：逐项复核并把 67/70 项标为 ✅（B2-02 标 WIP）。

## S7c/S7d（2026-12-01，托盘、独立窗口与构建链路解锁）

新增：

- `frontend/windows/runner/tray_icon.h` / `tray_icon.cpp`：Win32 自研托盘（`Shell_NotifyIconW`，回调 `WM_APP+101`，菜单 40001/40002，`%LOCALAPPDATA%\AgentWorkbench\tray_hint_shown` 控制提示一次）。纯 ASCII 源码 + `\uXXXX` 文案，规避 MSVC 936 代码页的 `C4819`/`C2001`。
- `frontend/windows/runner/session_window.h` / `session_window.cpp`：第二顶层窗口 + 独立 `FlutterViewController`（入口 `sessionWindowMain`），带 `AW_SESSION_TRACE`/`AW_SESSION_ENTRYPOINT`/`AW_SESSION_IMPELLER`/`AW_SESSION_THREAD` 诊断开关。
- `frontend/lib/windows/session_window.dart`：第二引擎入口 `runSessionWindow`、`SessionWindowApp`、`openIndependentSession/closeIndependentSession/listIndependentWindows/sessionWindowsSupported`。
- `scripts/acceptance_ui_s7c_tray.py`、`scripts/acceptance_ui_s7d_window.py`：托盘行为与窗口能力开关验收。

修改：

- `frontend/windows/runner/flutter_window.{h,cpp}`：托盘生命周期（OnCreate 建、OnDestroy 移除）、`WM_CLOSE` 隐藏、`WM_COMMAND` 菜单命令、`kSessionWindowClosed` 回收；新增 `agent_workbench/windows` 方法通道（`supportsSessionWindows/openSession/closeSession/listSessions`）与 `SessionWindowsEnabled()` 开关。
- `frontend/windows/runner/CMakeLists.txt`：加入 `tray_icon.cpp`、`session_window.cpp` 与 `shell32.lib`。
- `frontend/lib/core/backend_supervisor.dart`：新增 `AttachedBackendSupervisor`（复用主窗口后端，`shutdown()` 仅断开、不发 `/system/shutdown`）。
- `frontend/lib/main.dart`：新增 `@pragma('vm:entry-point')` 的 `sessionWindowMain` 与诊断入口 `minimalSessionMain`。
- `frontend/lib/ui/pages/workbench_page.dart`：头部新增「在独立窗口中打开」，仅在 `supportsSessionWindows=true` 时显示。
- `frontend/lib/ui/shell.dart`：`--probe=window` 先等会话加载再开窗，probe 输出补 `session_count/selected_id/window_error/session_windows`。
- `docs/migration/{01,02,03,04,05,06,07,08,MIGRATION-STATE}.md`：ISSUE-018/019/020 改写、新增 ISSUE-022、清单与证据同步。
## 约定

- `src/agent_workbench/ui/` 在 S1–S6 期间**不删除**（r11），仅在 S7 验收后移除。
- `frontend/`（Flutter）整体入库，`frontend/build/`、`.dart_tool/` 由 `.gitignore` 排除（S2 补充规则）。
- 生成的日志目录 `logs/` 不入库（S1 补充 `.gitignore`）。

## S7e 旧 GUI 移除（2026-12-01）

删除：
- `src/agent_workbench/ui/`（27 个 .py，13,312 行，含主窗口 v2、工作台、拓扑、任务、监督、记忆中心与约 15 个对话框）。
- `src/agent_workbench/app.py`（Qt 入口）。
- `tests/` 下 10 个纯 Qt 测试：`test_chat_scroll.py`、`test_composer_stop.py`、`test_error_card_integration.py`、`test_error_card_ui.py`、`test_execution_status_bar.py`、`test_memory_acceptance.py`、`test_memory_center_ui.py`、`test_memory_interactions.py`、`test_new_agent_dialog_routes.py`、`test_workspace_ui.py`；`test_session_deletion.py` 删掉末尾 Qt 用例，保留 3 条真实后端用例。
- `scripts/acceptance_p1_ui.py`（旧 UI 验收）、`docs/design/ui-v2/render_app_shots.py`（旧 UI 截图渲染器）。

修改：
- `src/agent_workbench/__main__.py`：`python -m agent_workbench` 现在启动 FastAPI 后端（`agent_workbench.api.server:main`），不再拉起 Qt 窗口。
- `pyproject.toml`：核心依赖移除 `PySide6==6.12.0`、`qasync==0.28.0`；`[project.scripts]` 改为 `agent-workbench = "agent_workbench.api.server:main"`。
- `requirements.lock`：移除 PySide6 五个组件、`shiboken6`、`qasync` 共 7 行。
- `packaging/AgentWorkbench.spec`：PyInstaller 入口由 `agent_workbench/app.py` 改为 `agent_workbench/api/server.py`（打包产物现在是后端服务，桌面端由 Flutter 交付）。
- `start-gui.cmd`：改为启动 `frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe`，缺失时提示先构建。
- `scripts/p0_verify.py`：依赖与模块自检去掉 PySide6/qasync/`agent_workbench.app`/`agent_workbench.ui.main_window`，改检 `agent_workbench.api.server`。
- `README.md`：技术栈改为 Flutter 桌面外壳 + FastAPI/asyncio 后端独立进程。
- `frontend/lib/windows/session_window.dart`、`frontend/windows/runner/flutter_window.cpp`、`scripts/acceptance_ui_s7d_window.py`：崩溃编号由 ISSUE-021 更正为 ISSUE-022。
