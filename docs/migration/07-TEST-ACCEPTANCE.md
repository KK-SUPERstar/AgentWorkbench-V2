# 07 · 测试验收

> 原则：真实调用、真实进程、真实数据库；Mock 仅限单元测试。每条验收必须有可复核证据（命令 + 输出或文件）。

## 1. 测试层次

| 层次 | 内容 | 工具 |
|---|---|---|
| 后端单元/集成 | 既有 41 个测试文件不改语义继续通过 | `pytest` |
| API 契约 | REST 状态码/字段/错误、鉴权、trace 透传 | `pytest` + `httpx.ASGITransport` |
| WS 契约 | 连接鉴权、事件序列、过滤、心跳、重连 | `pytest` + `websockets` |
| 生命周期 | 拉起→健康→shutdown→进程与子进程回收 | `scripts/acceptance_api_s1.py`（`shutdown_accepted` + `process_exited`）与 `scripts/acceptance_api_s3.py`（`backend_exit code=0`） |
| 前端 widget | 关键组件渲染与交互 | `flutter test` |
| 前端真实桌面 | 启动、登录态、对话流式、停止、切页 | 手工 + 截图 + 日志 |
| 功能清单核对 | `01-FEATURE-INVENTORY.md` 逐项 | 人工 + 证据链接 |

## 2. 验收检查表（S7 使用）

- [ ] `pytest -q` 全绿（含新增 API 测试）
- [ ] `/system/health` 返回 ready 且 pid 与启动日志一致
- [ ] 未带 token 的请求返回 401
- [ ] WS 事件包含 `trace_id/session_id/event_id`，与 `/system/logs/trace/{id}` 一致
- [ ] 前端启动后 `backend.json` 存在，`tasklist` 可见后端 python 进程
- [ ] 前端退出后 3s 内后端进程消失，Codex/Playwright 子进程无残留
- [ ] 强杀前端 → 后端因 parent-pid 失效自退
- [ ] 强杀后端 → 前端显示"连接中断/重连中"，恢复后状态对齐
- [ ] 七类日志文件均非空，字段齐全
- [ ] 功能清单 A01–A22、B1–B9、C1–C8 全部 ✅

| 2026-12-01 | S2 | `acceptance_ui_s2.ps1`：后端自动拉起、握手、首帧标记、20 会话、WS、优雅关闭、进程回收 | 全部通过 |
| 2026-12-01 | S2 | `acceptance_ui_capture.ps1` + 像素采样：`#111A2B`/`#0B1220` 真实界面 | 通过 |
| 2026-12-01 | S2 | `flutter analyze`（仅 info/deprecated）、`flutter test` 2/2 | 通过 |

| 2026-12-01 | S3 | `acceptance_api_s3.py`：8 条增量、文本累积、消息落库、工具调用/结果、无错误、stop、退出 0 | 17/17 通过 |
| 2026-12-01 | S3 | `acceptance_ui_s3.ps1`：前端 14 条增量、1 个工具卡、`list_files` 落库、截图、优雅关闭 | 通过 |
| 2026-12-01 | S4 | `acceptance_ui_s4.ps1`：5 页真实启动/数据加载/`--capture` 渲染图（59–84KB）+ 布局/预算/监督/记忆/守卫/任务/主题断言 | 全部通过（`artifacts/migration/s4/s4_ui_result.json` ok=true） |
| 2026-12-01 | S4 | `flutter analyze`（27 info/warning，无 error）、`flutter build windows --release` 成功 | 通过 |

## 3. 证据登记

| 日期 | 阶段 | 证据 | 结果 |
|---|---|---|---|
| 2026-12-01 | S7 | `pytest -q`（QT_QPA_PLATFORM=offscreen）：后端与旧 UI 测试未回归 | 330 passed / 1 skipped |
| 2026-12-01 | S7 | `acceptance_ui_s7a.py`：5 个 probe 各起真实 UI——命令面板打开、Inspector 可见、语言切 en 并落库、主题切 light 并落库、侧栏 340 并落库；5 张渲染图；5 次 WM_CLOSE 均 exit=0 且 `backend.json` 删除 | ok=true |
| 2026-12-01 | S7b | `scripts/acceptance_memory_s7b.py`：模型/会话/空间/授权、条目写入与详情、审计按动作筛选、条目硬删除、MEMORY.md 写读删 | 15/15 ok=true |
| 2026-12-01 | S7b2 | `flutter test`：新增 `markdown_text_test.dart`（标题/列表/引用/代码块/纯文本）+ 既有 2 个用例 | 4/4 通过 |
| 2026-12-01 | S7b2 | `scripts/acceptance_ui_s7b.py` 回归（page0/1/4/5 渲染 36–65KB、WM_CLOSE exit=0、`backend.json` 删除） | ok=true（exe 使用 03:07 `app.so`，见 ISSUE-020） |
| 2026-12-01 | S7b | `scripts/acceptance_ui_s7b.py`：page1/4/5 真实渲染（37/43/64KB）、WM_CLOSE exit=0、`backend.json` 删除 | ok=true |
| 2026-12-01 | S6 | `acceptance_logs_s6.py`：七类文件齐全、字段完整、agent（turn_started/turn_finished/model_call_done）、tool（args/duration_ms）、perf（cpu/rss/threads/handles/backlog）、process（start/listening/heartbeat/exit）、audit（permission_granted），同一 trace 覆盖 comm/agent/tool | ok=true |
| 2026-12-01 | S6 | `acceptance_ui_s6.py`：ui 侧 comm/process/perf/crash 齐全，崩溃报告含堆栈与 last_position，36 条后端记录与 UI 请求共享同一 trace，WM_CLOSE 后后端退出、`backend.json` 删除 | ok=true |
| 2026-12-01 | S0 | `flutter doctor`、`git bundle verify`、依赖 import | 通过 |
| 2026-12-01 | S1 | `scripts/acceptance_api_s1.py`：握手/鉴权/健康/模型/会话/上下文/错误映射/WS/日志/trace/shutdown/进程退出 | 18/18 通过 |
| 2026-12-01 | S5 | `scripts/acceptance_ui_s5.ps1`：8 个对话框各自真实启动（渲染图 64–90KB、`sessions_loaded=true`、关闭后 `backend.json` 删除且 python 退出），模型探测三项（文本流/工具调用/错误返回）通过，Agent 创建/改名/归档/删除、会话创建/删除（purge_all）、协作双向边 2 条、订阅创建/停用/删除、Web 账号创建/列出/删除、Codex 状态可读、记忆归档可读 | 通过（`artifacts/migration/s5/s5_ui_result.json` ok=true） |

| 2026-12-01 | S7c | `scripts/acceptance_ui_s7c_tray.py`：默认构建（无测试钩子）真实启动；`WM_CLOSE` 后窗口隐藏、进程与 HWND 存活、`tray_hint_shown` 落盘；再次 `WM_CLOSE` 仍不退出；`ShowWindow(SW_SHOW)` 恢复可见；phase2 重启后提示不重复（mtime 未变）、菜单退出（`WM_COMMAND 40002`）exit=0 且 `backend.json` 删除 | `artifacts/migration/s7c/tray_result.json` ok=true |
| 2026-12-01 | S7d | `scripts/acceptance_ui_s7d_window.py`：默认构建下 probe 收到 `PlatformException(unsupported…)`、窗口数 1、进程存活、`ui_exit_code=0`、`backend_removed=true`；开关打开（`AW_SESSION_WINDOWS=1`）时能拉出第二窗口。`crash_repro` 在开关打开时两次运行表现不同：一次 `second_window_seen=true / crashed=false`，一次 `second_window_seen=false / crashed=true`（`exit_code_hex=0xc0000005`），`reproduced` 均为 false——崩溃是随机竞态，完整复现证据在 `06-ISSUES.md` ISSUE-022 | `artifacts/migration/s7d/window_result.json` `gated.ok=true`（B8-09 已转为 DEFERRED） |
| 2026-12-01 | S7d | 构建链路复验：`flutter build windows --release` 成功；`app.so` 7,685,080 B（06:26:32）；`flutter analyze` 0 error / 0 warning；`pytest -q` 330 passed / 1 skipped | 通过（ISSUE-018/020 结论已改写） |
| 2026-12-01 | S7d | `scripts/acceptance_ui_s7b.py` 回归 4 页 + `s7b3_markdown.py`（73,307 B）+ `s7b3_printwindow.py`（5,184,054 B BMP / 61,489 B PNG） | 全部 ok=true |
| 2026-12-01 | S7e | 全量回归（移除前，HEAD `c81dc5b`）：`pytest` 330 passed / 1 skipped、`flutter analyze` 0 error / 0 warning / 49 info、`flutter test` 4/4、`flutter build windows --release`（`app.so` 7,685,080 B）；S1 18 项、S3、记忆 15 项、S4 五页、S5 八对话框、S6 七类日志、S7a 五探针、S7b 四页、S7b3、S7c、S7d 全部重跑 | `artifacts/migration/s7e/regression.json`、`s7e/*.log`、`s7e/s4|s5/*.json` |
| 2026-12-01 | S7e | 独立验收复核（独立 Agent，不复用主 Agent 结论）：亲自重跑 pytest/analyze/build/PrintWindow、目视截图、文档一致性、Qt 依赖审计、回滚点核对；判据 1/2/4 与 B8-09 默认禁用 PASS，判据 3/5 需补门槛（文档 10 处不符、回滚点落后 20 个提交） | `artifacts/migration/s7e/independent-review.md`（条件通过） |
| 2026-12-01 | S7e | 门槛补齐：`backup/pre-gui-removal` 标签 + `.snapshots/pre-gui-removal.bundle`（19,510,936 B，`bundle verify` 完整历史）；清单/STATE/证据登记 10 处修正；HEAD 重生成 `analyze.log` | 标签与 bundle 校验通过；远端推送因网络不可达待办（08-ROLLBACK §5） |
| 2026-12-01 | S7e | 移除旧 GUI 后验证：`.venv` 卸载 PySide6/shiboken6/qasync；`pytest` 246 passed / 1 skipped（减少的 84 条皆为 Qt 控件测试）；`import agent_workbench` 与 `python -m agent_workbench --help` 正常（后端参数）；S1（`process_exited exit=0`）、S3（`backend_exit code=0`）通过；Flutter PrintWindow 复验 `sessions_loaded=true / ui_exit_code=0 / backend_removed=true`（61,899 B）；S5 八对话框、S7c 托盘、S7d 门控复跑仍 ok=true（`s7e/s5-after/`、`s7c/tray_result.json`、`s7d/window_result.json`；门控提示文案已随重建更新为 ISSUE-022） | `s7e/pytest-after-removal.log`；`s7b3/printwindow_result.json`；`s7e/s5-after/s5_ui_result.json` |
## 4. 已知不验收项（如存在）

- B8-09 独立会话窗口：**延期交付**（用户决定，2026-12-01）。第二引擎间歇 `0xC0000005`（ISSUE-022，含最小入口复现）；实现/通道/开关保留、默认禁用（`supportsSessionWindows=false`），不计入 r11 本次验收门槛。
- B1-07/B9-07 托盘、B2-02 Markdown：**本轮已转正**，不再是已知不验收项（证据见下表）。
- 真实第三方模型流式（DeepSeek/Ark/OpenAI）：沿用 P0 证据，本轮未重复调用。
- WS 断线重连的前端交互：S2 已实现重连逻辑，未做真实断线实测。