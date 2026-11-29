# AGENTS.md — 接手与开发纪律

## 0. 当前阶段

- 阶段：P0 完成（API Agent）；P1/P2 基本完成；P3/P4 真实验收通过；可靠性 P0/P1 完成（有明确边界）；P5 未开始。
- 当前分支：`main`（唯一开发主线，不建 worktree）。
- 当前虚拟环境：`G:\AgentWorkbench\.venv`（Python 3.12.16）。
- 运行数据：`%LOCALAPPDATA%\AgentWorkbench`（不要提交）。
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 外部副作用幂等边界；见 `docs/ARCHITECTURE-V2.md`、`docs/RELIABILITY-P1.md`。
- 边界：V1.0 只验收 API Agent；Web Agent 仅完成机制 P0，不得显示为可用；Supervisor 冻结。
- 数据库：真实库已迁移到 Migration 5；迁移前备份在 `.acceptance/workbench_pre_migration5.db`（不要提交）。

任何接手者先读：

1. `Agent工作台_产品开发文档_V1.0.docx`（产品基线，逐条对照）
2. `PROGRESS.md`（阶段状态、已完成、下一步）
3. `docs/P0-VERIFICATION.md`（真实验证结论）
4. `docs/RELIABILITY-P1.md`（幂等边界、Task 预算、Migration 5）
5. 本文件

## 1. 不可违反的纪律

- 由主 Agent 独立完成开发，禁止创建子 Agent/Organizer。
- 只在 `G:\AgentWorkbench`、`main` 分支开发；不创建额外 worktree。
- 优先复用成熟开源 SDK 与官方模块；能直接复用 Pydantic AI Core / Harness 的，禁止重复造轮子。
- 不引入 A2A、MCP、独立 Web 后端、文档之外的复杂架构。
- 所有功能必须真实实现；禁止模拟数据、伪造验收结果。
- 每个阶段结束必须跑真实测试，并提交 Git。
- 不擅自扩大产品范围；不改其他工程文件；不合并旧工程、不发布远端。

## 2. 技术基线（P0 锁定）

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | 3.12.16 | 运行时 |
| pydantic-ai-slim | 2.77.0 | Agent 循环、模型适配、工具执行、流式事件 |
| pydantic-ai-harness | 0.77.0 | FileSystem / Shell / Compaction / Memory / ConversationStore |
| PySide6 | 6.12.0 | 桌面 UI |
| qasync | 0.28.0 | Qt 事件循环与 asyncio 集成 |
| aiosqlite | 0.22.1 | 异步 SQLite |
| httpx | 0.29.0 | 模型探测/HTTP |

依赖锁定文件：`requirements.lock`（由 `pip freeze` 生成，提交到仓库）。

## 3. 架构约定

- 单进程：Qt 主线程只负责界面；网络与调度在 asyncio；阻塞文件操作走线程池；终端走独立子进程。
- 模块边界：
  - `ui/` 只做展示与用户输入，不直接访问模型/SDK。
  - `application/` 统一用例，协调 runtime/storage/messaging。
  - `runtime/` 每会话一个 `SessionWorker`，同一会话同一时刻只执行一个推理轮次；`runtime/` 禁止 import PySide6。
  - `adapters/` 统一 `AgentAdapter`（send_message/wait_for_completion/get_output/get_status/cancel）；API Agent 用 Pydantic AI，Web Agent 仅占位且未通过 P0 前不得启用。
  - `providers/` 模型配置 → Pydantic AI Model 的薄适配；禁止把供应商逻辑散落到 runtime。
  - `tools/` 工具注册、权限、路径守卫；优先调用官方 `FileSystem` 与 `Workspace.run`。
  - `messaging/` 持久化投递 + asyncio 唤醒；数据库是事实来源。
  - `storage/` 迁移与仓储；所有写操作事务化。
  - `security/` DPAPI 凭据；密钥不落日志。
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
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m agent_workbench
.\.venv\Scripts\python.exe -m pip freeze > requirements.lock
```

打包（P5）：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\pyinstaller.exe packaging\agent_workbench.spec
```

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
