# 02 · 开发进度

> 每次阶段结束更新本文件并单独提交。状态：`未开始 / 进行中 / 完成`。

## 总览

| 阶段 | 状态 | 完成时间 | 提交 | 证据 |
|---|---|---|---|---|
| S0 基线与安全 | 完成 | 2026-12-01 | 见 `git log` | 分支、tag、bundle、docs、flutter doctor |
| S1 FastAPI 层 | 完成 | 2026-12-01 | 见 `git log` | `scripts/acceptance_api_s1.py` 18/18 通过 |
| S2 Flutter 外壳 | 完成 | 2026-12-01 | `b072edb` | 桌面启动/渲染/WS/优雅关闭 |
| S3 工作台 | 完成 | 2026-12-01 | `7bd6568` | 17/17 API、14 增量、工具卡、截图 |
| S4 五大页面 | 完成 | 2026-12-01 | 本次提交 | `s4_ui_result.json` ok=true、5 页渲染图 |
| S5 对话框全集 | 完成 | 2026-12-01 | 本次提交 | `s5_ui_result.json` ok=true、8 个对话框渲染图、写路径断言 |
| S6 七类日志 | 完成 | 2026-12-01 | 本次提交 | `backend_logs_result.json` ok=true、`s6_ui_result.json` ok=true |
| S7 验收与移除旧 GUI | 进行中（1 项被引擎阻塞） | — | `710e63b` + 本轮提交 | 构建链路已修复并重出 `app.so`（ISSUE-018/020 结论改写）；托盘（`s7c`）、Markdown（`s7b3`）、页面回归（`s7b`）ok=true；`pytest` 330/1 skipped、`flutter test` 4/4、`flutter analyze` 无 error；清单 70 项 **69 通过 / 1 延期（B8-09，ISSUE-022，默认禁用）/ 1 N/A**；按修订后的 r11 进入旧 GUI 移除 |

## S0 基线与安全（完成）

已完成：

1. 迁移分支 `feature/flutter-migration`（基于 main@0a2d644）；该分支已于 2026-12-02 快进合并进 `main` 并删除（`main` = `58ab457`）。
2. 完整备份：
   - 轻量标签 `backup/pre-flutter-migration`（指向 0a2d644）
   - 全历史 bundle `.snapshots/pre-flutter-migration.bundle`（16MB，`git bundle verify` 通过）
   - 恢复方式见 `08-ROLLBACK.md`
3. `.gitignore` 新增 `.tools/`（Flutter SDK 不入库）。
4. Flutter SDK 3.50.1 / Dart 3.14.0 安装于 `G:\AgentWorkbench\.tools\flutter`；`flutter doctor`：Flutter ✓、Windows ✓、Visual Studio ✓（Community 2026 18.12 + C++）、Chrome ✓、Android ✓；仅 maven.google.com 网络告警（不影响 Windows 桌面构建）。
5. 后端依赖 `fastapi 0.165.0 / uvicorn 0.55.0 / websockets 17.4` 装入 `.venv`。
6. `docs/migration/` 九件套建立，功能清单 22 后端项 + 68 前端项 + 8 日志项。

验证命令与结果：

- `git branch --show-current` → `feature/flutter-migration`
- `git bundle verify .snapshots/pre-flutter-migration.bundle` → 通过
- `.tools/flutter/bin/flutter --version` → 3.50.1 / Dart 3.14.0
- `.venv/Scripts/python.exe -c "import fastapi,uvicorn,websockets"` → OK

遗留/注意：

- Flutter SDK 首次运行会尝试 `git fetch --tags`（GitHub 被重置连接），不影响本地版本与构建；后续离线运行即可。
- `maven.google.com` 超时只影响 Android 构建，Windows 桌面用 `download.flutter.io`。

## S1 FastAPI 层（完成）

新增（`src/agent_workbench/api/`）：

- `server.py`：进程入口。参数 `--host/--port/--token/--parent-pid/--data-dir/--log-dir/--handshake/--shutdown-timeout`；自建监听 socket（端口 0 由系统分配）后写 `backend.json` 握手文件；父进程消失自退；收到 `/system/shutdown` 后停服务并回收 runtime/Codex/Playwright。
- `app.py`：应用工厂。Bearer 鉴权依赖、Trace 中间件（`X-Trace-Id` 透传/生成、耗时、请求与响应日志）、异常映射（KeyError→404、ValueError→400、PermissionError→403、其他→500+崩溃日志）。
- `events.py`：`EventHub` 订阅既有 `EventBus`，扇出到全部 WS 连接；每连接 4000 条队列，满时丢旧保新并计入 `perf.dropped`；15s ping、30s 无 pong 关闭。
- `logging_setup.py`：七类 JSONL 日志 + `trace_scope` 上下文（trace/span/session/task/turn）。
- `perf.py`：ctypes 采样 CPU/内存/线程/句柄（不新增依赖）。
- `state.py`：运行时状态与 session→trace 索引。
- `schemas.py`：请求模型（与 AppService 签名对齐）。
- `routers/`：system、models、agents、accounts、sessions、collab、tasks、supervisors、memory、settings、ws。
- `runtime/events.py`（小改）：新增 `set_trace_provider`，让事件携带当前请求 trace，不改事件语义。

接口数量：REST 约 95 个端点 + WS `/events`；覆盖 `01-FEATURE-INVENTORY.md` 的 A01–A22 全部后端能力。

真实测试（`scripts/acceptance_api_s1.py`，18 项全过）：

| 项 | 结果 |
|---|---|
| 握手文件写入、端口分配 | PASS（port=22606） |
| 无 token 拒绝 | PASS 401 |
| `/system/health` ready | PASS |
| 建模型/建会话/列会话/上下文/权限 | PASS |
| 404/400 错误映射 | PASS |
| WS hello + `session_created` 事件 | PASS |
| comm/process 日志与 trace 查询（3 条） | PASS |
| `/system/shutdown` → 进程退出码 0 | PASS（4.6s） |
| 七类日志文件齐全 | PASS |

已知边界：

- `send_message` 的真实模型调用未在 S1 验收（无有效 Key），留给 S3 用现有 Key 或本地 Codex 真实验证。
- WS 事件不落盘，仅实时推送；历史事件仍查 `/sessions/{id}/events`（数据库为事实来源）。

## S2 Flutter 外壳（完成）

新增 `frontend/`（Flutter 3.50.1 / Dart 3.14，Windows 桌面）：

- `lib/core/app_paths.dart`：`%LOCALAPPDATA%\AgentWorkbench` 状态根、仓库根与 `.venv` 解释器发现（支持 `AW_BASE_DIR`/`AW_REPO_ROOT`/`AW_PYTHON` 覆盖）。
- `lib/core/backend_supervisor.dart`：拉起后端（`python -m agent_workbench.api.server`，随机端口、随机 token、`--parent-pid`、握手文件、日志目录），轮询 `/system/health`，5s 心跳、连续 3 次失败转 `degraded`（故障隔离，不静默重启），退出时先 `/system/shutdown` 再等待，超时 `taskkill /T /F` 回收进程树。
- `lib/core/api_client.dart`：REST 客户端，每请求带 `X-Trace-Id`，错误映射为 `ApiException(status, code, message, traceId)`。
- `lib/core/event_socket.dart`：WS 客户端，0.5s→8s 指数退避重连、ping/pong、40s 静默判定、会话订阅。
- `lib/core/app_store.dart`：会话列表/选中/上下文、事件驱动刷新、后端与 WS 状态。
- `lib/core/frontend_log.dart`：前端写同一七类 JSONL（`side=ui`）。
- `lib/ui/`：主题令牌（明暗两套，沿用 Qt 配色）、Shell（64px 导航栏 + 292px 会话侧栏 + 顶栏 + 六页索引栈）、组件（Pill/Dot/StatCard/EmptyState/StatusBanner）。
- 六页首版：工作台（历史消息 + 发送 + 停止）、拓扑（节点/协作边）、任务（统计/列表/详情/暂停恢复取消）、监督（监督器/告警流）、记忆中心（空间/归档/授权/审计/设置五 Tab）、设置（主题/模型/账号/设置/后端进程）。
- `windows/runner/main.cpp`：窗口标题 `AgentWorkbench`、默认 1440×900。
- `lib/smoke_probe.dart`：最小渲染探针（仅诊断用）。

真实验收（`scripts/acceptance_ui_s2.ps1` + `scripts/acceptance_ui_capture.ps1`）：

| 项 | 结果 |
|---|---|
| 启动后自动拉起后端（python 子进程 + 握手文件） | PASS（port=22979, pid=5604） |
| 首帧标记 `ui_ready.json`（会话 20、已选中会话） | PASS |
| 窗口渲染（截图 + 像素采样 #111A2B/#0B1220） | PASS |
| WS 连接（顶栏"WS 已连接"） | PASS |
| REST 会话列表（20 条，comm.log 200） | PASS |
| WM_CLOSE 优雅退出 | PASS |
| 退出后 `backend.json` 删除、python 子进程消失 | PASS |

已知边界：本轮截图曾出现纯白窗口，定位为"截图早于首帧呈现"，非渲染缺陷（见 `06-ISSUES.md` ISSUE-004）；S3 仍需真实流式对话验收。

## S3 工作台（完成）

实现（`frontend/lib/core/live_turn.dart`、`app_store.dart`、`ui/workbench/*`、`ui/pages/workbench_page.dart`）：

- 实时状态：`LiveTurn`（文本增量、工具列表、状态、计时）/ `LiveTool`；`AppStore` 处理 `turn_started`、`assistant_delta`、`assistant_done`、`assistant_interrupted`、`tool_call`、`tool_result`、`turn_finished`、`turn_error`、`session_status`，并按会话保存错误载荷。
- 渲染：历史消息（REST）+ 流式气泡 + 工具卡（参数/输出/错误/耗时，可折叠）+ 错误卡 + 执行状态栏。
- 错误卡：中文标题/解释/可能原因/建议、HTTP 状态、`Retry-After` 倒计时、重试、继续（新请求）、查看日志（按 session 过滤的四类日志）、复制、原始错误（chain + traceback）。
- 状态栏：模型/工具/空闲三态、计时、已完成工具计数、会话状态。
- Composer：Enter 发送 / Shift+Enter 换行、停止/发送切换、工作目录绑定对话框、权限菜单（写入/终端）、记忆菜单（授予读取 本次/15 分钟/长期、记忆中心、记忆设置）。
- 前端日志：`ui_stream_delta`、`ui_tool_card_opened` 写入同一 JSONL，可与后端行按 session/turn 对齐。

真实验收：

`scripts/acceptance_api_s3.py`（本地 OpenAI 兼容流式服务 `scripts/fake_openai_stream.py`，不调用外部 API）：17/17 通过——8 条 `assistant_delta`、文本"流式应答：第一段，第二段，完成。"、消息落库、`list_files` 工具调用与结果广播、工具结果落库、无 turn_error、stop 接口、后端退出码 0。

`scripts/acceptance_ui_s3.ps1`（真实桌面 + 真实后端 + 假流式服务）：UI 收到 14 条增量（前端 agent.log）、1 个工具卡（tool.log）、`list_files` 持久化、截图 `artifacts/migration/s3/s3_workbench.png`（工具卡 success 252ms + 最终答案 + 状态栏 + Composer）、优雅关闭且无残留进程。

修复：状态栏在 `list_files success` 后仍显示"工具执行中"，因 `finished` 未识别 `success`；改为"非 running/pending/queued 即结束"（见 `06-ISSUES.md` ISSUE-008）。

残留：真实的第三方模型流式（DeepSeek/Ark/OpenAI）本轮未重复调用（已有 P0 证据），S7 若需要可用既有 Key 复验。

## S4 五大页面（完成）

实现：

- 拓扑：`ui/topology/topology_canvas.dart`（InteractiveViewer 平移/缩放、节点拖拽、有向边 CustomPainter、双向箭头、连线模式、自动布局）+ `ui/pages/topology_page.dart`（真实 `/collaborations` 与 `/collaborations/{id}/edges`、节点/协作详情面板、协作暂停/恢复/结束、连线建立协作、布局持久化 `settings.topology.layout`）。
- 任务：预算条（limits/usage/exceeded/blocked）、Turn/投递/预算事件列表、暂停/恢复（预算阻塞时三选一：追加/解除/结束）、取消；“恢复与核验”页签：待恢复任务、uncertain 投递（requeue/accept/discard + force + 处理记录）、Turn 人工核验（confirmed_done/confirmed_not_done/abandoned）。
- 监督：新建/编辑/删除监督器（模型、目标会话、模式、自动暂停）、监督摘要 digest、告警流按级别过滤、向监督器提问。
- 记忆中心：空间创建/归档、条目搜索/新建/编辑/删除/恢复、授权创建/撤销/清理过期、继承（inherit/transfer/merge）、工作组成员增删、审计、设置编辑。
- 设置：主题写入 `settings.theme`、语言、Harness 守卫策略读写、守卫事件、运行时设置编辑、模型/账号清单、后端进程控制。

验收（真实进程 + 真实数据 + 真实渲染）：

- `scripts/acceptance_ui_s4.ps1`：同一数据目录启动 5 次（page=1..5），每次真实拉起后端、加载 4 个会话，用 `--capture` 从渲染树读回 PNG（59–84KB），并断言 `settings.topology.layout`、任务预算 4 项、监督器编辑、记忆条目编辑、协作边、守卫 `max_steps=55`、任务暂停/恢复、主题写入；每页退出后 `backend.json` 删除、python 子进程消失。
- 结果：`artifacts/migration/s4/s4_ui_result.json`（ok=true）、`artifacts/migration/s4/capture/page1..5.png`。

修复：页面在 `AppStore.boot()` 完成前初始化导致数据为空（ISSUE-009）；屏幕捕获在 VM 上白屏，改为 `RepaintBoundary.toImage` 内部渲染捕获（ISSUE-010）；任务页默认选中带执行预算的任务，避免协作任务的 `max_deliveries` 遮蔽预算条（ISSUE-011）。

## S5 对话框全集（完成）

实现（`frontend/lib/ui/dialogs/`，2,826 行）：

- 模型管理：真实 `/models` 列表与详情，新建/编辑（名称、供应商、base_url、模型 ID、上下文、输出、超时、API Key），探测（`/models/probe` 展示文本流/工具调用/错误返回三项结果），启停、删除。
- Agent 配置库：`/agents` 列表与详情、四路线（pydantic_ai/codex/web_playwright）与权限、记忆作用域、新建/编辑/归档/取消归档/删除。
- 新建会话：四路线选择（API Agent / Web Agent / Native Agent / A2A 保留）+ 名称、Agent 配置、模型、工作目录、权限（写入/终端/危险命令）、长期记忆与记忆隔离、系统提示；写入走 `POST /sessions`。
- 协作 Builder：成员勾选、发起/配对、模式（中继/广播）、方向（单向/双向）、最大投递、Token/模型调用/工具调用/时长预算、初始任务、有向边增删，提交 `POST /collaborations`。
- 会话订阅与监听：现有订阅列表、协作与触发模式（observe/wake）、事件范围、来源会话、批量窗口/每次唤醒上限/每分钟唤醒/冷却/链深/待处理上限/优先级；创建、停用、删除，状态行显示 `state/total/watching/paused`。
- 账号：Web 账号（名称/URL/平台/新增/删除/忙碌）与 Codex 账号（状态、登录、登出）两个 Tab。
- 会话确认框：删除会话三选一记忆模式、删除后记忆归档（导入目标/导入/永久删除）、Turn 人工核验（confirmed_done / confirmed_not_done / abandoned）。
- 入口接线：顶栏“新建会话”、侧栏“配置库”、会话右键菜单（打开工作台/订阅监听/监督此会话/人工核验/记忆归档/归档/删除/刷新）、设置页四个管理入口、拓扑页连线建协作。

验收（`scripts/acceptance_ui_s5.ps1`，同一数据根 + 真实后端 + `RepaintBoundary` 渲染捕获）：

- 8 个对话框各自启动一次，`--dialog=<name>` 打开目标对话框，渲染图 64–90KB，均显示真实数据（模型列表与详情、Agent 列表、两会话成员、协作下拉、订阅表单、账号双 Tab、空归档、删除会话三选项）。
- 写路径断言：模型探测 `ok=true`（文本流 7 增量 + `probe_echo` 工具调用 + 非法模型 404）、Agent 创建/PATCH 角色/归档/取消归档/删除、会话创建与 `memory_mode=purge_all` 删除、协作双向边 2 条、订阅创建/停用/删除、Web 账号创建/列出/删除、Codex 状态可读、`/memory/archives` 可读。
- 每次关闭 UI 后 `backend.json` 删除、python 子进程退出；结果 `artifacts/migration/s5/s5_ui_result.json`（ok=true）。

修复：订阅来源误传订阅者自身（ISSUE-012）；模型探测需假服务支持工具调用与非法模型错误（ISSUE-013）；验收脚本中文比较串导致 PowerShell 解析失败（ISSUE-014）；对话框截图互相覆盖（ISSUE-015）。

## S6 七类日志与崩溃报告（完成）

后端（`api/events.py`、`api/app.py`、`api/logging_setup.py`）：

- `EventHub._on_event` 把执行事件镜像进 `agent`/`tool`：`turn_started`、`model_call_done`、`turn_finished`、`turn_error`、`session_status`；`tool_call` 记参数与状态，`tool_result` 记状态、耗时、退出码、错误与结果摘要。文本增量不入日志（避免逐 token 噪声）。
- 中间件补 `comm.request`（method/path/query/client），与 `response`/`response_error` 成对；WS 侧 `ws_open`/`ws_timeout`/`ws_close`。
- `process`：start/startup_phase/listening/heartbeat/parent_lost/signal/shutdown_*/exit；`perf`：每 15s 采样 cpu/rss/threads/handles/queue_backlog/ws_clients/dropped；`crash`：request_crash / backend_crash / boot_crash / ws_crash（含 stack 与 last_position）。
- `LogHub.tail` 合并后端文件与前端 `<cat>.ui.log`（按 ts 排序），`/system/logs/*` 与 trace 聚合仍可用。

前端（`event_socket.dart`、`api_client.dart`、`backend_supervisor.dart`、`frontend_log.dart`、`main.dart`）：

- 通信：`ws_connecting`/`ws_open`/`ws_error`/`ws_closed`/`ws_timeout`/`ws_reconnect`（reason/attempt/delay）/`ws_close_requested`；`http_request`/`http_response`/`http_error`/`http_timeout`（method/path/status/duration/trace）。
- 进程：`ui_start`、`backend_spawn`（backend_pid/parent_pid/log_dir）、`backend_ready`（port）、`backend_exit`（code/expected/stderr_tail）、`backend_degraded`（missed）、`backend_stop`、`ui_exit`。
- 性能：每 15s 写 `ui_perf`（rss_mb/max_rss_mb/event_loop_lag_ms/backend_pid/sessions）。
- 崩溃报告：`FlutterError.onError` 与 `PlatformDispatcher.onError` 写 `crash`，含异常、40 行堆栈与 `last_position`（崩溃前最后动作，新增 `FrontendLog.lastAction` 兜底）；`--crash-test` 钩子用真实 `FlutterError.reportError` 验证链路。

日志文件分离：后端写 `<cat>.log`，前端写 `<cat>.ui.log`（同目录），读取端合并（ISSUE-016、ADR-011）。

验收：

- `scripts/acceptance_logs_s6.py`：真实后端 + 假 provider，驱动一次带工具调用的轮次、WS 连接/断开、心跳与 perf 采样、优雅关闭；断言七类文件齐全、记录字段完整（ts/side/cat/event/level/pid/trace_id/span_id/session_id/task_id/turn_id）、agent 有 turn_started/turn_finished、tool 有 args 与 duration_ms、perf 有 cpu/rss/threads/handles/backlog、process 有 start/listening/heartbeat/exit、audit 有 permission_granted，同一 trace 同时出现在 comm/agent/tool（`backend_logs_result.json` ok=true）。
- `scripts/acceptance_ui_s6.py`：真实桌面 + `--crash-test`，UI 拉起的后端共享同一日志目录；断言 ui 侧 comm（http_*/ws_*）、process（ui_start/backend_spawn/backend_ready/backend_stop/ui_exit）、perf（ui_perf）、crash（ui_crash 带 stack 与 last_position），36 条后端记录与 UI 请求共享同一 trace，WM_CLOSE 后后端退出且 `backend.json` 删除（`s6_ui_result.json` ok=true）。

## S7 全量验收与旧 GUI 移除（完成）

**范围修订（用户决定）**：B8-09 独立会话窗口转为延期交付项——实现、方法通道、`AW_SESSION_WINDOWS` 开关保留、默认禁用，故障记录留在 ISSUE-022，不计入 r11 门槛。清单修订为 70 项 = 69 通过 / 1 DEFERRED（全表无 N/A）。

**S7e 全量回归**（`artifacts/migration/s7e/`）：`pytest` 330 passed / 1 skipped；`flutter analyze` 0 error / 0 warning（49 info）；`flutter test` 4/4；`flutter build windows --release` 成功（`app.so` 7,685,080 B）；S1 API 18 项、S3 API、记忆 15 项、S4 五页、S5 八对话框、S6 七类日志、S7a 五探针、S7b 四页、S7b3 Markdown/PrintWindow、S7c 托盘、S7d 独立窗口门控全部重跑通过。每个 UI 脚本都断言 `ui_exit_code=0` 且 `runtime/backend.json` 被删除，覆盖进程生命周期与资源释放。

**独立验收复核**：另起独立验收 Agent（不复用主 Agent 结论）复核五项判据：亲自重跑 pytest/analyze/build/PrintWindow、目视确认截图、文档一致性、Qt 依赖安全审计、回滚点。结论为「条件通过」：代码安全项全 PASS（后端/Runtime/Task Planner/调度对 Qt 命中 0），两项门槛先补齐——回滚点只覆盖迁移前 `0a2d644`（落后 20 个提交），以及 10 处文档统计/证据登记与事实不符。报告：`artifacts/migration/s7e/independent-review.md`。

**门槛补齐**：① 新建 `backup/pre-gui-removal` 标签 + `.snapshots/pre-gui-removal.bundle`（19.5 MB，`--all`，`git bundle verify` 记录完整历史）；远端推送因本机到 github.com 的网络不可达而未完成，已在 08-ROLLBACK 记录待办。② 修正清单口径（69 ✅ / 1 DEFERRED）、STATE 陈旧统计、`acceptance_lifecycle.py` 不存在、`app.so` 体积、ISSUE-021/022 编号串号，并在 HEAD 重新生成 `analyze.log`。

**旧 GUI 移除**：删除 `src/agent_workbench/ui/`（27 个 .py）、`app.py`；`__main__.py` 改为转调 `agent_workbench.api.server:main`；`pyproject.toml` 去掉 `PySide6`/`qasync` 并把 `agent-workbench` 入口指向 `agent_workbench.api.server:main`；`requirements.lock` 去 7 行 Qt 组件；`packaging/AgentWorkbench.spec` 入口改为 `api/server.py`；`start-gui.cmd` 改为启动 Flutter Release；删除 10 个纯 Qt 测试与 `test_session_deletion.py` 的 Qt 用例（保留 3 条后端用例）、`scripts/acceptance_p1_ui.py`、`docs/design/ui-v2/render_app_shots.py`；`scripts/p0_verify.py` 与 README 技术栈同步。

**移除后验证**：`.venv` 真正卸载 PySide6/shiboken6/qasync 后，`pytest` 246 passed / 1 skipped（减少的 84 条全为 Qt 控件测试），`agent_workbench` 与 `agent_workbench.api.server` 导入正常，`python -m agent_workbench --help` 输出后端参数，S1（含 `process_exited exit=0`）与 S3（`backend_exit code=0`）通过，Flutter 桌面端 PrintWindow 复验 `sessions_loaded=true / ui_exit_code=0 / backend_removed=true`（61,899 B）——证明 Python 后端、Runtime、Task Planner、Agent 调度不依赖 Qt。

## 阶段记录模版

- 阶段：Sx
- 变更文件：
- 新增接口：
- 已核对功能项（ID）：
- 真实测试与证据：
- 已知问题：