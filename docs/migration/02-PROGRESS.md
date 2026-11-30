# 02 · 开发进度

> 每次阶段结束更新本文件并单独提交。状态：`未开始 / 进行中 / 完成`。

## 总览

| 阶段 | 状态 | 完成时间 | 提交 | 证据 |
|---|---|---|---|---|
| S0 基线与安全 | 完成 | 2026-12-01 | 见 `git log` | 分支、tag、bundle、docs、flutter doctor |
| S1 FastAPI 层 | 完成 | 2026-12-01 | 见 `git log` | `scripts/acceptance_api_s1.py` 18/18 通过 |
| S2 Flutter 外壳 | 未开始 | — | — | — |
| S3 工作台 | 未开始 | — | — | — |
| S4 五大页面 | 未开始 | — | — | — |
| S5 对话框全集 | 未开始 | — | — | — |
| S6 七类日志 | 未开始 | — | — | — |
| S7 验收与移除旧 GUI | 未开始 | — | — | — |

## S0 基线与安全（完成）

已完成：

1. 迁移分支 `feature/flutter-migration`（基于 main@0a2d644）。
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

## 阶段记录模版

- 阶段：Sx
- 变更文件：
- 新增接口：
- 已核对功能项（ID）：
- 真实测试与证据：
- 已知问题：