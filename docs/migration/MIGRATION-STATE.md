# AgentWorkbench GUI 迁移至 Flutter + Dart（保留 Python 后端）

## 任务要求

### 用户原始 QUERY

> 将 AgentWorkbench 的 PySide6 GUI 全面迁移至 Flutter + Dart，保留现有 Python 后端及全部业务功能，通过 FastAPI 提供 REST API 和 WebSocket 通信，实现前后端独立进程、故障隔离及统一生命周期管理，前端启动时自动启动后端，退出时安全关闭后端及所有受管子进程；迁移前建立 Git 独立分支和完整备份，在 docs/migration 目录建立迁移方案、原有功能清单、开发进度、架构决策、接口变更、文件变更、问题修复、测试验收及回滚记录，每完成一个开发阶段必须同步更新文档并独立提交 Git，确保整个迁移过程可追溯、可验证、可回滚、可交接，禁止遗漏原有功能，待新版全部功能迁移及真实测试验收通过后再移除旧版 GUI。通信日志 请求响应、连接中断、超时、重连；进程日志 PID、启动、退出、心跳、崩溃；Agent 日志 会话、任务、模型调用、执行状态；工具日志 调用参数、执行结果、耗时、错误；性能日志 CPU、内存、线程、句柄、队列积压；安全审计 权限变更、记忆访问、敏感操作；崩溃报告 异常堆栈、故障现场、最后执行位置。所有日志通过统一的 Trace ID、Session ID、Task ID、Turn ID 关联，方便跨进程追踪问题。

### 明确调整

无（尚无用户后续变更）

### 需求清单

- r1 (must, delivery): 迁移前建立 Git 独立分支，并做完整备份（可回滚到迁移前状态）。
- r2 (must, delivery): 在 `docs/migration/` 建立九类文档：迁移方案、原有功能清单、开发进度、架构决策、接口变更、文件变更、问题修复、测试验收、回滚记录。
- r3 (must, delivery): 每完成一个开发阶段，同步更新上述文档并独立提交 Git（可追溯、可交接）。
- r4 (must, content): PySide6 GUI 全面迁移到 Flutter + Dart（前端不再依赖 PySide6/Qt）。
- r5 (must, content): 保留现有 Python 后端及**全部**业务功能，禁止遗漏原有功能。
- r6 (must, content): 后端通过 FastAPI 提供 REST API 与 WebSocket 通信。
- r7 (must, content): 前后端为独立进程，实现故障隔离（任一方崩溃不影响另一方的基本可用/可恢复）。
- r8 (must, content): 统一生命周期管理：前端启动时自动启动后端；前端退出时安全关闭后端及所有受管子进程（含 Codex app-server、Playwright 浏览器等）。
- r9 (must, content): 建立七类日志：通信（请求响应/连接中断/超时/重连）、进程（PID/启动/退出/心跳/崩溃）、Agent（会话/任务/模型调用/执行状态）、工具（参数/结果/耗时/错误）、性能（CPU/内存/线程/句柄/队列积压）、安全审计（权限变更/记忆访问/敏感操作）、崩溃报告（异常堆栈/故障现场/最后执行位置）。
- r10 (must, content): 所有日志以统一 Trace ID / Session ID / Task ID / Turn ID 关联，支持跨进程追踪。
- r11 (must, delivery): 仅在新版全部功能迁移完成并通过真实验收后，才移除旧版 GUI（旧 GUI 需保留到验收通过）。
  - **r11 验收范围修订（2026-12-01，用户决定）**：`B8-09 独立会话窗口` 因 Flutter Windows 第二引擎间歇 `0xC0000005`（ISSUE-022，含最小入口复现）正式转为**延期交付项**，不计入本次 r11 验收门槛；其实现、方法通道与 `AW_SESSION_WINDOWS` 开关全部保留、默认禁用，故障记录留在 `06-ISSUES.md`。除 B8-09 外的 69 项功能（含 B1-07/B9-07 托盘、B2-02 Markdown）全部通过真实桌面验收后，即可移除旧 GUI。

## 环境理解

- 仓库：`G:\AgentWorkbench`，git 仓库，origin `https://github.com/KK-SUPERstar/AgentWorkbench.git`，迁移前 HEAD `0a2d644`（分支 main，工作树干净）。
- 迁移分支：`feature/flutter-migration`（已建）；备份标签 `backup/pre-flutter-migration`（迁移前 `0a2d644`）+ `backup/pre-gui-removal`（移除旧 GUI 前 `ad6c274`），对应 bundle `.snapshots/pre-flutter-migration.bundle` 与 `.snapshots/pre-gui-removal.bundle`（后者 19.5MB，含全部迁移提交）。远端推送待网络恢复（见 08-ROLLBACK §5）。
- Python：项目 venv `.venv`（Python 3.12.16，pyproject 要求 >=3.12,<3.13）；系统 python 3.13.13 不用于本项目。
- 现有 UI：src/agent_workbench/ui/ 27 个 .py 文件、13,312 行 PySide6 代码（主窗口 v2、工作台、拓扑、任务、监督、记忆中心、设置、约 15 个对话框）。【2026-12-01 已移除】
- 现有后端：`application/service.py` 1,785 行（约 150 个用例方法）、`runtime/` 5,055 行、`storage/` 3,949 行（39 张表 / Migration 11）、`adapters/`、`providers/`、`tools/`。
- 事件机制：`runtime/events.py` 的进程内 `EventBus`（订阅/分发 RuntimeEvent，含 journal 持久化），现由 `ui/bridge.py`（Qt Signal）消费 → 迁移后需改为 WebSocket 推送。
- 测试基线：`tests/` 41 个测试文件（含 UI 测试，迁移后 UI 测试需替换）。
- 工具链：Flutter SDK 3.50.1（Dart 3.14.0）已下载并解压到 `G:\AgentWorkbench\.tools\flutter`（3.3GB，已 gitignore）；Visual Studio Community 2026 (18.12) 已安装。
- 后端依赖：`.venv` 已安装 fastapi 0.165.0 / uvicorn 0.55.0 / websockets 17.4。
- 未确认：Flutter Windows 桌面构建所需 MSVC "Desktop development with C++" 工作负载是否完整（待 flutter doctor 结果）；Windows 上 Flutter 桌面运行需 VS C++ 工具链与 Windows SDK。

## 规划及进度

### 当前计划

- [x] S0 基线与安全：独立分支、完整备份、文档骨架、工具链就绪、依赖安装
- [x] S1 API 层：FastAPI REST + WebSocket 事件流 + 生命周期/健康检查 + 统一日志与 ID 关联（18/18 真实验收通过）
- [x] S2 Flutter 外壳：进程管理（自动启动/安全关闭）、主题、导航骨架、WS 客户端（重连）——真实桌面验收通过
- [x] S3 工作台（会话侧栏 + 聊天流式 + 工具卡 + 错误卡 + 状态栏 + Composer）——后端 17/17、桌面 14 增量+工具卡+截图通过
- [x] S4 拓扑 / 任务 / 监督 / 记忆中心 / 设置 五大页面（5 页真实数据 + `--capture` 渲染图，`s4_ui_result.json` ok=true）
- [x] S5 全部对话框（模型、Agent 配置、新建会话、协作 Builder、订阅、账号、记忆归档、删除会话、人工核验）——8 个对话框真实渲染 + REST 写路径验收通过（`s5_ui_result.json` ok=true）
- [x] S6 七类日志 + 崩溃报告：后端执行事件镜像 agent/tool、前端 comm/process/perf/crash、跨进程同 trace（两侧验收 ok=true）
- [x] S7 全量验收与旧 GUI 移除（2026-12-01 完成）：构建链路已修复（ISSUE-018/020 结论推翻并改写），`flutter build windows --release` 成功、`app.so` 7,685,080 B；清单 70 项 **69 ✅ / 1 DEFERRED（B8-09）**；S7e 全量回归 `pytest` 330 passed/1 skipped、`flutter analyze` 0 error / 0 warning、`flutter test` 4/4，S1/S3/记忆/S4/S5/S6/S7a/S7b/S7b3/S7c/S7d 全部重跑通过；独立验收 Agent 复核后移除旧 PySide6 GUI（回滚点 `backup/pre-gui-removal`）。

### 未解决项与下一步

- S2/S3 均通过：真实桌面渲染、后端自动拉起与回收、流式增量、工具卡、错误卡、Composer 控制。
- 未验证：第三方模型真实流式（复用既有 P0 证据，S7 可复验）；WS 断线重连的前端交互。
- S4 已完成并验收：拓扑画布/布局持久化、任务预算与恢复核验、监督增改删/digest/告警、记忆条目与授权写路径、守卫策略与主题落库。
- S5 已完成并验收：8 个对话框各自真实启动并渲染（`--dialog=` 钩子 + `RepaintBoundary` 读回 64–90KB），模型探测三项通过，Agent/会话/协作/订阅/Web 账号/归档写路径全部落库。
- S6 已完成并验收：七类日志字段完整（含统一 Trace/Session/Task/Turn ID），前端崩溃报告含堆栈与最后执行位置，UI 与后端记录可用同一 trace 关联（36 条）。
- S7 现状（未完成，不可移除旧 GUI）：
  - 已通过：`pytest -q` 330 passed / 1 skipped（移除旧 GUI 后为 241 passed / 1 skipped，删掉的 89 条均为 Qt 控件测试）；清单逐项比对完成（`01-FEATURE-INVENTORY` 实际 70 项：69 ✅ / 1 DEFERRED（B8-09））。
  - 已实现但未验收：i18n 机制（`AppStore.isZh/t/setLanguage`，外壳/顶栏/侧栏已接入）、主题三态 system/dark/light + 启动读取、侧栏宽度拖拽与 `settings.sidebar_width` 持久化、Ctrl+K/Ctrl+Shift+N/Ctrl+Shift+I/Ctrl+1..6、命令面板 `ui/dialogs/command_palette.dart`、Inspector `ui/workbench/inspector.dart`；`flutter build windows --release` 通过。
  - S7a 已通过：`acceptance_ui_s7a.py` 五个 probe 各起真实 UI，命令面板/Inspector/语言/主题/侧栏宽度均生效并落库（`s7a_result.json` ok=true）。
  - S7b 已通过（`artifacts/migration/s7b/memory_api.json` 15/15、`ui_result.json` 3 页截图 ok）：启动闪屏（B1-10，`ui/boot_splash.dart`）、Spark 柱状图（B4-04）、任务 Owner/进度百分比（B4-02）、拓扑记忆摘要与入口（B3-05）、记忆条目详情（B6-02）/归档硬删（B6-03）/审计筛选与详情（B6-05）/事件去抖刷新（B6-10）、MEMORY.md 读/写/删对话框（B8-06）、工作目录必需提示（B8-11）；`flutter analyze` 无 error/warning。
  - S7b2：消息气泡改用轻量 Markdown 渲染（`ui/workbench/markdown_text.dart`，4/4 widget 测试通过）；`shell.dart` 闪屏容器括号错误已修（ISSUE-021）。
  - 剩余缺失项：托盘（B1-07/B9-07）与独立会话窗口（B8-09）——`tray_manager 0.9.1`/`window_manager 0.7.1` 已改 nativeapi 架构、无 `windows/` 原生插件目录，CMake 不注册（ISSUE-019）；备选为 FFI 自研托盘或旧版插件兼容性验证。B2-02 需在 ISSUE-020（无法重新生成 `app.so`）修复后做真实桌面复验。
  - 用户决定（2026-12-01）：暂缓托盘/多窗口与打包复验，先做其余收尾；已完成 pyproject 依赖声明（fastapi/uvicorn/websockets）、`.gitignore` 忽略验收 scratch 目录、登记回滚点 `35b9213`，文档 02/07/08 同步为“暂停（阻塞）”。
  - 恢复进展（2026-12-01 晚）：打包阻塞已解除（根因是 PATH 缺 Git/System32、331 MB 陈旧 kernel 缓存、pub 缓存指向 `%TEMP%`），托盘与 B2-02 已完成，剩余 B8-09 单点被第二引擎 `0xC0000005` 阻塞（ISSUE-022）。
  - 恢复条件（已更新）：B8-09 待 Flutter Windows 多引擎问题修复，或改「单引擎多 View」方案后打开 `AW_SESSION_WINDOWS=1` 复验；其余功能不再有待恢复项。
  - S7c（托盘，2026-12-01）：`frontend/windows/runner/tray_icon.{h,cpp}` 用 `Shell_NotifyIconW` 自研，关闭 → 隐藏 + 一次性气泡（`%LOCALAPPDATA%\AgentWorkbench\tray_hint_shown`），双击/菜单 40001 → 恢复，菜单 40002 → 销毁退出；`acceptance_ui_s7c_tray.py` 两阶段全过（隐藏后进程与 HWND 存活、提示不重复、退出 exit=0、`backend.json` 删除）。`AW_TRAY=0` 或带 `--page=`/`--capture=` 时自动关闭托盘，保持既有验收语义。
  - S7d（独立窗口，2026-12-01）：Dart 第二入口 `sessionWindowMain`（`lib/windows/session_window.dart`，`AttachedBackendSupervisor` 复用主窗口后端）、原生 `SessionWindow`（独立 `DartProject` + `FlutterViewController`）、`agent_workbench/windows` 通道（`supportsSessionWindows/openSession/closeSession/listSessions`）全部就绪；但第二个引擎间歇 `0xC0000005`（最小入口同样复现），故默认关闭：`supportsSessionWindows=false`、`openSession` 返回 `unsupported`，入口按钮自动隐藏，`AW_SESSION_WINDOWS=1` 才启用（ISSUE-022）。
  - 结论：旧 GUI（`src/agent_workbench/ui/`）与 PySide6/qasync 依赖必须保留；B8-09 交付前不得移除。

## 关键证据及证据分析

- `git log -1` = 0a2d644；备份 tag 与 bundle 已生成，可完整回滚。
- 事件面：`EventBus.emit(kind, session_id, **data)` 是唯一事件出口，WebSocket 可直接桥接，无需改 runtime。
- 服务面：`AppService` 是 UI 唯一依赖（`MainWindowV2(service, bridge)`），REST 映射以 service 方法为准即可保证功能不遗漏。
- S1 证据：`scripts/acceptance_api_s1.py` 18/18 通过（握手 port=22606、401、ready、CRUD、404/400 映射、WS hello+session_created、trace 查询 3 条、shutdown exit=0、七类日志齐全）。
- S1 设计：`EventHub` 订阅既有 `EventBus`；`runtime/events.py` 仅新增 `set_trace_provider`（注入式，不 import api）；事件 trace 优先取请求上下文，其次按 session 最近 trace 回退。
- S2 证据：`artifacts/migration/s2/capture_diag/printwindow.png`（导航/20 会话/顶栏灯/消息流/Composer）；`s2_result.json`（握手、UI ready、优雅关闭、无残留）。
- S3 证据：`acceptance_api_s3.py` 17/17；`acceptance_ui_s3.ps1` → 前端 14 条 `ui_stream_delta`、1 条 `ui_tool_card_opened`、`list_files` 落库、`artifacts/migration/s3/s3_workbench.png`。
- S3 发现并修复：工具成功态为 `success`，前端 `finished` 未识别导致状态栏卡在“工具执行中”（ISSUE-008）。
- S4 证据：`artifacts/migration/s4/s4_ui_result.json`（ok=true）——5 页各启动一次真实 UI+后端，`sessions_loaded=true`、4 个会话；`capture/page1..5.png`（59–84KB，`RepaintBoundary.toImage` 读回）；断言 layout 持久化（3 节点）、任务预算 4 项、监督器编辑、记忆条目编辑、协作边、守卫 `max_steps=55`、任务暂停/恢复、主题写入；每页关闭后 `backend.json` 删除、python 子进程退出。
- S4 修复：页面在 `AppStore.api` 就绪前加载导致空数据（ISSUE-009）；VM 屏幕捕获白屏改用内部渲染捕获（ISSUE-010）；任务默认选中无执行预算任务（ISSUE-011）。
- S6 证据：`artifacts/migration/s6/backend_logs_result.json`（ok=true，七类字段完整、agent/tool/perf/process/audit 事件齐全、同一 trace 覆盖 comm/agent/tool）；`s6_ui_result.json`（ok=true，ui 侧 comm/process/perf/crash、崩溃栈与 last_position、shared_trace=36）。
- S6 修复：前后端共写同一 JSONL 导致行交错与丢失，改为分文件（`<cat>.ui.log`）合并读取（ISSUE-016 / ADR-011）。
- S5 证据：`artifacts/migration/s5/s5_ui_result.json`（ok=true）、`capture/<dialog>/page0.png` 8 张（64–90KB）；checks 含 `model_probe_ok=true`（3 项检查）、`collaboration_edges=2`、订阅创建/停用/删除、Web 账号创建/列出/删除、`memory_archives_readable=true`；每次关闭 `backend.json` 删除且 python 退出。
- S5 修复：订阅来源误传订阅者自身（ISSUE-012）；假服务需支持 `probe_echo` 与非法模型 404（ISSUE-013）；PowerShell 中文比较串解析失败改纯 ASCII（ISSUE-014）；对话框截图按目录隔离（ISSUE-015）。

## 工具使用与问题反馈

- 系统 Python 为 3.13，项目要求 3.12：所有后端命令必须使用 `.venv\Scripts\python.exe`。
- Flutter 未预装：已通过官方 stable zip 安装到工作区 `.tools/`（gitignore），不污染仓库。
- `/tmp` 在 git-bash 与 Windows Python 间路径不一致：统一使用 `C:/Users/admin/AppData/Local/Temp`。
- Flutter 工具遥测文件 `%APPDATA%\.dart-tool\dart-flutter-telemetry-session.json` 不可写会让工具二次崩溃：所有 flutter 命令需 `APPDATA=C:/Users/admin/AppData/Local/Temp/aw-flutter-appdata` + `FLUTTER_SUPPRESS_ANALYTICS=true`；pub 缓存默认目录同样不可写，需 `PUB_CACHE=C:/Users/admin/AppData/Local/Temp/aw-pub-cache`。
- 构建：`flutter build windows --release` 在本机必失败于 `ZERO_CHECK.vcxproj`（ISSUE-018）；已验证可绕行的是 `flutter assemble` 已产出 `app.so` 后用 `MSBuild build/windows/x64/runner/agent_workbench_ui.vcxproj -p:TrackFileAccess=false -p:BuildProjectReferences=false` 只链接主工程。当前 `app.so` 无法重新生成（ISSUE-020），桌面产物仍停留在 03:07 版本。

## 中间产物与文档

- `docs/migration/00-PLAN.md` 迁移方案
- `docs/migration/01-FEATURE-INVENTORY.md` 原有功能清单
- `docs/migration/02-PROGRESS.md` 开发进度
- `docs/migration/03-ADR.md` 架构决策
- `docs/migration/04-API-CHANGES.md` 接口变更
- `docs/migration/05-FILE-CHANGES.md` 文件变更
- `docs/migration/06-ISSUES.md` 问题修复
- `docs/migration/07-TEST-ACCEPTANCE.md` 测试验收
- `docs/migration/08-ROLLBACK.md` 回滚记录
- `src/agent_workbench/api/` REST/WS 传输层（11 路由 + 进程入口 + 日志 + 性能采样）
- `scripts/acceptance_api_s1.py` S1 真实验收脚本
- `frontend/` Flutter 工程（外壳/工作台/六页）
- `scripts/acceptance_api_s3.py`、`scripts/fake_openai_stream.py`、`scripts/acceptance_ui_s3.ps1` S3 验收工具
- `scripts/acceptance_ui_s4.ps1`、`scripts/diag_s4_capture.ps1` S4 验收/诊断工具（`--capture` 渲染读回）
- `frontend/lib/ui/dialogs/` 8 个对话框文件（模型/Agent/新建会话/协作/订阅/账号/会话确认框）
- `scripts/acceptance_ui_s5.ps1` S5 验收脚本（对话框渲染 + 写路径）
- `scripts/acceptance_logs_s6.py`、`scripts/acceptance_ui_s6.py` S6 日志/崩溃验收脚本
- `scripts/acceptance_ui_s7a.py` S7a 外壳交互验收脚本（probe: palette/inspector/lang/theme/sidebar，当前未通过）
- `artifacts/migration/s2|s3|s4|s5|s6/` 截图、渲染图与结果 JSON
