# 03 · 架构决策记录（ADR）

## ADR-001 后端只加传输层，不改业务层

- 决策：`AppService` / `runtime` / `storage` 等保持原有语义，FastAPI 作为新包 `src/agent_workbench/api/` 直接调用 `AppService` 的现有方法。
- 理由：r5 要求全部业务功能保留且不遗漏；重写业务层风险远大于加传输层；现有 41 个测试可继续守护。
- 代价：REST 层需为约 150 个方法做显式映射（用统一序列化助手降低样板）。

## ADR-002 传输层用 FastAPI + 原生 WebSocket

- 决策：REST 用 FastAPI（已在 venv），事件用原生 `websocket` 路由（`/events`），不用 Socket.IO。
- 理由：Dart 侧 `web_socket_channel` 可直接连；减少协议依赖；事件已是 JSON 可序列化。
- 约束：WS 只推送，不接受复杂指令（指令走 REST），保证幂等与可审计。

## ADR-003 事件桥接：EventBus → EventHub 扇出

- 决策：新增 `api/events.py#EventHub`，订阅既有 `EventBus`，把 `RuntimeEvent` 序列化后广播给所有 WS 连接；支持 `?session_id=&kinds=` 过滤。
- 理由：`EventBus` 已是唯一事件出口（含 journal 落库），替换 `ui/bridge.py`（Qt Signal）即可，零侵入 runtime。
- 线程：EventBus 可能在非 asyncio 线程 emit；EventHub 通过 `asyncio.run_coroutine_threadsafe` 回投主循环。

## ADR-004 进程模型与生命周期

- 决策：前端（Flutter）为父进程，后端（`python -m agent_workbench.server`）为子进程。
  - 启动：前端绑定临时端口（system-assigned），生成 token，`Process.start` 传 `--port 0 --token ... --parent-pid ... --data-dir --log-dir`；后端写 `backend.json`（端口/pid）后前端轮询 `/system/health`。
  - 退出：前端先 `POST /system/shutdown`，等进程退出（超时 10s → kill tree）。
  - 兜底：后端 watch `--parent-pid`，父进程消失即自退；前端 watchdog 检测后端死亡并提示重启（不自动重启以免掩盖崩溃）。
- 理由：满足 r7 故障隔离与 r8 生命周期；端口 0 避免冲突；token 阻止本机他进程调用。
- 单实例：`data-dir/backend.lock` 文件锁，重复启动直接复用已有实例。

## ADR-005 鉴权与绑定

- 决策：所有 HTTP/WS 要求 `Authorization: Bearer <token>`（WS 用 query token），服务只监听 `127.0.0.1`。
- 理由：本机多用户/多进程环境下的最小可行防护；不引入账号体系（非目标）。

## ADR-006 Flutter 状态管理

- 决策：不引入重量级框架，使用 `ChangeNotifier` + `ValueListenableBuilder` + 轻量 `Store` 基类；跨页共享 `AppStore`（会话/事件/连接状态）。
- 理由：仓库要求复用成熟能力但避免范围膨胀；Flutter 内置即可满足；后续可平滑换 Riverpod。

## ADR-007 拓扑图实现

- 决策：`CustomPainter` + `InteractiveViewer` 复刻节点/有向边/缩放/连线，位置存 `settings`（`topology.layout`）以保持与旧版一致。
- 理由：不引第三方图库，避免新依赖与不一致交互。

## ADR-008 日志体系

- 决策：七类日志写同一 `log-dir` 下 JSONL：`comm.log`、`process.log`、`agent.log`、`tool.log`、`perf.log`、`audit.log`、`crash.log`；统一字段 `ts,trace_id,span_id,session_id,task_id,turn_id,pid,side,event,level,data`。
- 关联：请求头 `X-Trace-Id`（无则生成）贯穿 REST → EventHub → runtime 事件 → 子进程；`contextvars` 保存当前 trace，工具调用与 Agent 事件自动携带。
- 理由：r9/r10 直接映射；JSONL 便于 grep/jq 与后续分析。

## ADR-011 前后端日志分文件写（同目录合并读取）

- 决策：后端写 `<category>.log`，前端写 `<category>.ui.log`；读取端（`LogHub.tail`、`/system/logs/*`、trace 聚合、验收脚本）按 `ts` 合并两侧。
- 理由：S6 实测两进程同时 append 同一 JSONL 出现行交错与整类行丢失（Windows 追加写非行级原子），分文件后每次写入是完整行。
- 代价：日志目录多 7 个文件，读取需合并；`side` 字段仍区分来源，trace/session/task/turn 关联不变。

## ADR-009 安全审计与敏感操作

- 决策：权限授予/撤销、记忆读写/授权/删除、模型 Key 变更、删除会话、强制预算等写审计行（`audit.log` + 既有 `memory_access_log` 表不变）。
- 理由：r9 的"敏感操作"需要可追溯；不改变既有数据库审计语义。

## ADR-010 旧 GUI 迁移策略

- 决策：`src/agent_workbench/ui/` 在 S1–S6 期间保留可运行（用 `python -m agent_workbench` 仍可启动 Qt），Flutter 版独立 `frontend/`；S7 验收通过后同一提交移除 `ui/`、`qasync/PySide6` 依赖与 Qt 专用测试。
- 理由：r11 要求验收后才移除；双轨期便于对照功能与回滚。
## ADR-012 托盘与独立窗口改用 runner 内 Win32 实现

- 决策：不用 `tray_manager`/`window_manager` 插件，直接在 `frontend/windows/runner/` 写 Win32：
  - 托盘用 `Shell_NotifyIconW`（`tray_icon.cpp`），关闭 → 隐藏、双击/菜单恢复、菜单退出，提示仅一次用 `%LOCALAPPDATA%\AgentWorkbench\tray_hint_shown`。
  - 独立窗口用 `SessionWindow`（第二 `FlutterViewController` + `sessionWindowMain` 入口）+ `agent_workbench/windows` 方法通道。
- 理由：两个插件已改 nativeapi 架构，包里没有 `windows/` 原生工程，CMake 插件列表为空（ISSUE-019）；自研不引入新依赖、不改变 Dart/后端契约。
- 代价：原生代码进 runner（需保持 ASCII 源码以规避 MSVC 936 代码页错误）；第二引擎在本机间歇 `0xC0000005`（ISSUE-022），故默认关闭，仅 `AW_SESSION_WINDOWS=1` 启用。

## ADR-013 移除旧 PySide6 GUI，`python -m agent_workbench` 语义改为后端

- 背景：r11 规定「69 项功能通过真实桌面验收后移除旧 GUI」；S7e 全量回归与独立复核通过了代码安全门槛（后端/Runtime/Task Planner/Agent 调度对 Qt 命中 0）。
- 决策：
  1. 删除 `src/agent_workbench/ui/` 与 `app.py`，`PySide6`/`qasync` 从核心依赖、锁文件与打包入口移除；桌面端唯一入口是 Flutter Release（`start-gui.cmd` → `agent_workbench_ui.exe`）。
  2. `python -m agent_workbench` 保留命令面，但改为启动 FastAPI 后端（`agent_workbench.api.server:main`）。理由：Flutter 外壳本来就以 `python -m agent_workbench.api.server` 拉起后端，让包级入口与之一致，避免「模块名指向已删除代码」的悬空入口；`[project.scripts] agent-workbench` 同步指向同一入口。
  3. 打包脚本（PyInstaller spec）只产出后端可执行文件；桌面交付以 Flutter 构建为准。
  4. 保留回滚点 `backup/pre-gui-removal` 与 `.snapshots/pre-gui-removal.bundle`；回滚即 `git checkout backup/pre-gui-removal` 并重装依赖。
- 影响：`pytest` 从 330 降到 246（减少的 84 条全部是 Qt 控件测试）。UI 行为改由 Flutter widget 测试（4 条）与真实桌面验收脚本（S4/S5/S6/S7a–S7d）覆盖；后端语义测试（记忆生命周期、会话删除、预算、幂等等）未减少。
- 替代方案与否决原因：保留 `app.py` 作为「薄壳打印提示」——会让 `python -m agent_workbench` 成为无意义命令，且仍牵出 Qt 可选依赖，故否决。

