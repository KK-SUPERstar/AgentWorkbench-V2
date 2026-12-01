# AGENTS.md — 接手与开发纪律

## 0. 当前阶段

- 阶段：P0–P9 通过；Flutter 迁移 R1 + R2 通过并冻结（`r2-freeze-20261201` → `920360e`）；R3 双线进行中（群组会话已入库，前端已复核修复）。
- 工作树与分支（**双线并行，2026-12-01 起**）：
  - 验收主线：`G:\AgentWorkbench`，分支 `feature/flutter-migration`，**只做验收与治理，不写功能代码**。
  - 功能开发线：`G:\AW-GROUP`（独立 worktree），分支 `feature/group-collaboration`，由 Agent A 独占写入。
- 当前虚拟环境：`G:\AgentWorkbench\.venv`（Python 3.12.16）。
- 运行数据：`%LOCALAPPDATA%\AgentWorkbench`（不要提交）。
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 外部副作用幂等边界；见 `docs/ARCHITECTURE-V2.md`、`docs/RELIABILITY-P1.md`。
- 边界：V1.0 只验收 API Agent；Web Agent 仅完成机制 P0，不得显示为可用；Supervisor 冻结。
- 数据库：真实库已迁移到 Migration 13（群组表）；迁移前备份在 `.acceptance/workbench_pre_migration5.db`（不要提交）。

任何接手者先读：

1. `docs/plan/PARALLEL-DEV-PROTOCOL.md`（双线所有权、准入、节奏；**先读这一份**）
2. `PROGRESS.md`（阶段状态、已完成、下一步）
3. `docs/audit/R2.6-ACCEPTANCE.md`、`docs/audit/R3-GROUP-FRONTEND-VERIFY.md`（最近两次验收的真实数字与边界）
4. `docs/audit/FEATURE-PARITY-GATE.md`（能力对齐门禁怎么判）
5. 本文件

## 1. 不可违反的纪律

- 由主 Agent 独立完成开发，禁止创建子 Agent/Organizer。
- **一棵树只能有一个写入者**（2026-12-01 修订，覆盖旧条款「只在 `G:\AgentWorkbench`、`main` 分支开发；不创建额外 worktree」）。
  - 功能开发只在 `G:\AW-GROUP` + `feature/group-collaboration`；验收主线 `G:\AgentWorkbench` 不得写入功能代码。
  - 原因：R2.6 验收时两边同时写主树，同一 commit 连跑三次得到 3 / 6 / 11 个不同失败，只能靠 `git archive` 快照才验出真结论。
  - 验收一律在**提交快照**上跑，不在活的开发树上跑；禁止在别人正在写的树里 `checkout` / `stash` / 移动文件。
- 优先复用成熟开源 SDK 与官方模块；能直接复用 Pydantic AI Core / Harness 的，禁止重复造轮子。
- 禁止「能编译」冒充「已验收」：界面改动必须真实启动 + 截图，测试必须证明用户操作触发了真实 API。
- 所有功能必须真实实现；禁止模拟数据、伪造验收结果；禁止通过扩大白名单/豁免绕过门禁。
- 每个工作包独立提交、独立回归；功能与 lint 修复不得混在同一提交。
- 不擅自扩大产品范围；不改其他工程文件；不合并旧工程、不发布远端。

## 2. 技术基线（P0 锁定）

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | 3.12.16 | 运行时 |
| pydantic-ai-slim | 2.77.0 | Agent 循环、模型适配、工具执行、流式事件 |
| pydantic-ai-harness | 0.77.0 | FileSystem / Shell / Compaction / Memory / ConversationStore |
| Flutter / Dart | 3.50.1 / 3.14.0 | 桌面外壳（`frontend/`，不再使用 Qt/PySide6） |
| material_ui | ^1.1.0 | 前端组件入口（禁止再用 `package:flutter/material.dart`） |
| http / web_socket_channel | ^1.6.0 / ^3.0.3 | REST 与 WS |
| aiosqlite | 0.22.1 | 异步 SQLite |
| httpx | 0.29.0 | 模型探测/HTTP |

依赖锁定文件：`requirements.lock`（由 `pip freeze` 生成，提交到仓库）。

## 3. 架构约定

- 单进程：Flutter 主 isolate 只负责界面（`frontend/`）；网络与调度在 Python asyncio；阻塞文件操作走线程池；终端走独立子进程。
- 模块边界：
  - `frontend/lib/ui/` 只做展示与用户输入，全部经 `AppStore` → `ApiClient`，不直连后端 HTTP。
  - `application/` 统一用例，协调 runtime/storage/messaging。
  - `runtime/` 每会话一个 `SessionWorker`，同一会话同一时刻只执行一个推理轮次；`runtime/` 不得依赖任何 UI 框架。
  - `adapters/` 统一 `AgentAdapter`（send_message/wait_for_completion/get_output/get_status/cancel）；API Agent 用 Pydantic AI，Web Agent 仅占位且未通过 P0 前不得启用。
  - `providers/` 模型配置 → Pydantic AI Model 的薄适配；禁止把供应商逻辑散落到 runtime。
  - `tools/` 工具注册、权限、路径守卫；优先调用官方 `FileSystem` 与 `Workspace.run`。
  - `messaging/` 持久化投递 + asyncio 唤醒；数据库是事实来源。
  - `storage/` 迁移与仓储；所有写操作事务化。
  - `security/` DPAPI 凭据；密钥不落日志。
- 群组会话（R3）：`runtime/group_ops.py` 只做确定性接力控制，不另建执行器；接力只由数据库 `completed` 终态触发，`failed/interrupted/cancelled/uncertain` 一律不接力；`agent_groups` / `group_members` 为 Migration 13，成员仍是独立 Session。
- 协作拓扑：`collaboration_members` + `collaboration_edges` 有向图；完成事件只按出边投递；relay 模式不注册 `send_message` 工具，active 模式才注册。
- 模型历史使用官方 `SqliteConversationStore` 持久化；UI 消息与工具审计用自有表，两者通过 `turn_id` 关联。
- 上下文压缩使用官方 `TieredCompaction`（ClearToolResults + SummarizingCompaction）。
- 记忆使用官方 `Memory(SqliteMemoryStore)`，namespace 按会话隔离，默认关闭、会话设置显式开启。
- 终端在 Windows 上使用官方 `Workspace.run`（`WindowsWorkspaceBackend`），不要自己实现 PowerShell 执行器。
- 外部副作用统一经 `runtime/side_effects.py`：稳定键 `v2:<scope>:<tool>:<canonical_args_hash>`；只有 `write_file`/`apply_patch`/只读命令可 `local_cache` 复用，非只读命令必须 `uncertain_only`，不得统一套用缓存。
- Task 预算统一经 `runtime/budget.py`：Token/模型调用/工具调用/墙钟四类硬上限；超限暂停写 `budget_blocked` 与 `budget_events`，人工 `force_budget` 才能继续。
- 禁止宣称所有外部副作用绝对幂等；没有 HTTP/API 工具时，`server_idempotent` 只是预留分支。
- `apply_patch` 是唯一需要自实现的工具（官方无 unified diff 工具），执行前后仍走官方 `Workspace.read_text/write_text`。

## 4. 开发命令

```powershell
cd G:\AgentWorkbench
.\.venv\Scripts\python.exe scripts\check_boundaries.py --strict-size   # 规模 + 能力对齐
.\.venv\Scripts\python.exe -m pytest -q                                # 需独立数据目录
.\.venv\Scripts\python.exe -m pip freeze > requirements.lock
```

`pytest` 必须带独立数据目录，避免碰真实库：

```powershell
$env:AGENT_WORKBENCH_DATA_DIR="$env:TEMP\aw-dev"; .\.venv\Scripts\python.exe -m pytest -q
```

前端（Flutter 3.50.1 在 `G:\AgentWorkbench\.tools\flutter`）：

```powershell
cd G:\AgentWorkbench\frontend
& "G:\AgentWorkbench\.tools\flutter\bin\flutter.bat" analyze
& "G:\AgentWorkbench\.tools\flutter\bin\flutter.bat" test
& "G:\AgentWorkbench\.tools\flutter\bin\flutter.bat" build windows --release
```

Release 产物：`frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe`。真实运行验收用 `--page=<0..6>`、`--capture=<dir>`、`--probe=font` 等探针（页序：0 工作台 / 1 拓扑 / 2 任务 / 3 监督 / 4 记忆中心 / 5 群组 / 6 设置）。

## 5. 会话中断恢复清单

1. `git status` / `git log --oneline -10` 看最后提交。
2. 读 `PROGRESS.md` 的“当前阶段 / 下一步”。
3. 若在阶段中间：读该阶段小节与 `docs/` 下对应报告；不要重跑已完成的真实请求（会重复计费）。
4. 检查 `artifacts/` 是否有本轮证据；没有则补跑。
5. 继续开发前先跑 `pytest -q`，确认基线绿。

## 6. 验收红线

- 不允许把 Mock 结果当作端到端验收依据；Mock 仅用于单元测试。
- 不允许把 HTTP 200 当作模型能力验证；必须验证文本流、工具调用、错误返回。
- 不允许把“服务可用”显示为“模型正在执行”；状态必须来自真实 turn 状态。
- 不允许静默重放 `uncertain` 的外部操作。
- 不允许把本地缓存当作所有外部操作的幂等证明；必须按策略说明保证边界。
- 不允许在日志、数据库明文、导出配置中出现 API Key。
