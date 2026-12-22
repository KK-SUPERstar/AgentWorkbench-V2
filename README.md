# AgentWorkbench-V2

Windows 11 本地优先的多会话智能 Agent 工作台。一个桌面进程内运行多个独立会话：每个会话绑定自己的模型、工作目录、系统提示词与工具权限；会话之间可通过持久化内部消息总线自动接力或主动通信；所有工具调用有真实审计记录。

> 当前状态：P0（API Agent 主链路）通过；P1/P2 基本完成；P3/P4 真实验收通过；可靠性 P0/P1 完成（有明确边界）；P5 安装包通过；P6 产品体验通过；P7 Web Agent 独立验证闭环通过；P8 Native Agent（官方 Codex App Server）已接入；P9 Web Agent 已作为普通 Agent 接入 Runtime；Session-Centric 增量（AgentProfile、会话订阅、多协作图、会话中心 UI、Migration 8）已完成 R0–R6 真实验收，五项已知边界未验收。产品基线见 `Agent工作台_产品开发文档_V1.0.docx`；阶段进度与真实证据见 `PROGRESS.md`、`docs/ADR-SESSION-CENTRIC.md`、`docs/CODEX-NATIVE.md`、`docs/RELIABILITY-P0.md`、`docs/RELIABILITY-P1.md`、`docs/MEMORY-AUDIT.md`。

## 核心能力（V1.0）

- 模型配置持久化；API Key 经 Windows DPAPI 加密，不进入普通数据库、日志或导出配置。
- 多会话独立上下文；支持同模型多会话与异构模型。
- 流式输出、工具调用表、停止、后台执行。
- 本地工具：`list_files`、`read_file`、`search_files`、`write_file`、`apply_patch`、`run_command`、`git_status`。
- 会话级权限：默认只读；显式开启写入与终端。
- 会话通信：relay 自动接力 / active 主动通信；用户可配置有向通信边，支持双向、顺序、循环、广播；持久化投递、去重、预算与异常状态。
- 执行事件审计：`execution_events` 持久化 turn、工具、命令、文件变更、测试结果、模型输出与 usage，供后续 Supervisor 消费。
- 断线恢复：SQLite WAL + 待处理投递扫描 + 180 秒空闲 watchdog；结果未知的外部操作标记 `uncertain`，不自动重放。
- 强杀恢复：运行中进程被强制结束后，turn 标记 `interrupted`，工具/外部副作用/在途投递标记 `uncertain`；提供人工核验、接受、放弃、强制重新排队。
- Task/Turn/Delivery 分离：Task 有独立生命周期、参与会话、目标、预算、进度与验收；一个 Task 可包含多个 Agent、多个 Turn 和多次 Delivery。
- 本地记忆：项目记忆、共享任务记忆、会话记忆；每轮注入项目/任务背景，任务轮次自动写交接摘要；支持记忆查看、编辑、删除。
- 跨模型上下文：同一会话切换供应商/模型后保留对话历史与项目/任务记忆。
- 外部副作用幂等：稳定键 `v2:<scope>:<tool>:<args_hash>`；`write_file`/`apply_patch` 与只读命令可缓存复用，非只读命令一律 `uncertain_only`，不确定结果不自动重放。
- Task 预算：Token、模型调用、工具调用、墙钟四类硬上限；超限自动暂停，非强制恢复被拒绝，人工确认后可 override 并留审计事件。
- 外部副作用审计：`write_file`、`apply_patch`、`run_command` 记录幂等键、参数哈希、执行状态、策略、尝试次数与人工处置结果。
- 关闭主窗口隐藏到托盘，后台 worker 继续运行。
- 四类 Agent 路线：API Agent（`pydantic_ai`）、Web Agent（`web_playwright`，浏览器账号 + 本地工具，已接入 Runtime）、Native Agent（`codex`，官方 app-server + ChatGPT 账号）、A2A Agent（仅保留路线）。
- Native Agent 与 API Agent 平权：同一套 Runtime/消息总线/Task/预算/Supervisor；Codex 自带 shell、apply_patch、MCP 与沙箱；审批按会话权限自动裁决并逐条留痕；线程 id 持久化，支持关掉重开续聊。

## 技术基线

- Python 3.12
- Flutter 3.50（Windows 桌面外壳）+ FastAPI/asyncio 后端（独立进程，`agent_workbench.api.server`）
- SQLite（WAL）
- Pydantic AI 2.77.0（仅作为 API Agent 适配器内部执行引擎）
- Pydantic AI Harness 0.77.0（官方 FileSystem/Workspace/Compaction/Memory/ConversationStore 能力库）
- 统一 `AgentAdapter`：API Agent、Web Agent、Native Agent（Codex app-server）均已实现；A2A 仅保留路线。

## 快速开始（开发）

```powershell
# 1) 创建虚拟环境（Python 3.12）
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2) 运行测试
.\.venv\Scripts\python.exe -m pytest

# 3) 启动桌面应用
.\.venv\Scripts\python.exe -m agent_workbench
```

运行数据默认位于 `%LOCALAPPDATA%\AgentWorkbench`，与源码、用户工程分离。

Web Agent（已接入 GUI，Open WebUI 预设）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-web-p0.lock
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts\p0_web_adapter.py
```

该适配器只验证本地 fixture，不登录 ChatGPT/Claude，不代表真实平台可用。

## 目录

```
src/agent_workbench/
  api/           FastAPI 后端（桌面端为 frontend/ 的 Flutter 外壳）
  application/   统一用例
  runtime/       事件驱动多会话调度、取消、会话 worker
  adapters/      统一 AgentAdapter；Pydantic AI / Web 占位
  providers/     模型适配与真实连接探测
  tools/         工具注册、权限、路径守卫、补丁
  messaging/     持久化投递与唤醒
  storage/       迁移与仓储
  security/      DPAPI 凭据
tests/           单元、集成、真实验收
docs/            P0 验证、架构、V1.1 设计
scripts/         P0 验证、Web 机制探测
artifacts/p0/    P0 真实证据 JSON
```

## 文档

- `PROGRESS.md`：阶段门禁、当前进度、恢复指引
- `AGENTS.md`：开发纪律与接手说明
- `docs/P0-VERIFICATION.md`：P0 真实技术验证报告
- `docs/ARCHITECTURE-V2.md`：统一 Adapter、事件驱动 Runtime、有向拓扑决策
- `docs/RELIABILITY-P0.md`：强杀、uncertain 恢复、DNS/TLS/响应丢失、Task 实体
- `docs/RELIABILITY-P1.md`：外部副作用幂等边界、Task 预算、多 Agent 聚合与 Migration 5
- `docs/ADR-SESSION-CENTRIC.md`：Session-Centric、AgentProfile、订阅、协作图与验收门禁
- `docs/DATA-MODEL-SESSION-CENTRIC.md`：Migration 8、事件日志、收件箱、唤醒与恢复
- `docs/MEMORY-AUDIT.md`：项目/共享/会话记忆与跨模型上下文
- `docs/WEB-AGENT.md`：Web Agent 接入、账号、恢复、权限与验收
- `docs/V1.1-WEB-SESSION-AGENT.md`：Web 登录 Agent 的早期设计提案

## 安全说明

- 默认只读；写入与终端权限必须由用户显式开启。
- 终端权限属于高风险能力；路径守卫不能约束任意 shell 命令。
- 不承诺进程级安全沙箱；不要在工作区放置无关敏感凭据。
- API Key 仅以 DPAPI 密文落盘，运行时解密到内存，日志统一脱敏。

## 文档地图（V2 仓库）

以下为本仓的阅读入口；旧阶段文档保留历史证据，不能直接替代当前源码与验收记录。

| 主题 | 阅读入口 |
|---|---|
| 当前进度与接手 | [PROGRESS](PROGRESS.md)、[AGENTS](AGENTS.md) |
| 架构与会话模型 | [架构 V2](docs/ARCHITECTURE-V2.md)、[Session-Centric ADR](docs/ADR-SESSION-CENTRIC.md)、[数据模型](docs/DATA-MODEL-SESSION-CENTRIC.md) |
| Agent 适配 | [Codex Native](docs/CODEX-NATIVE.md)、[Web Agent](docs/WEB-AGENT.md)、[会话执行环境](docs/SESSION-EXECUTION-ENVIRONMENT.md) |
| 消息和协作 | [Signal Hub](docs/SIGNAL-HUB.md)、[消息专题](docs/messaging/) |
| 可靠性与验收 | [P0 验证](docs/P0-VERIFICATION.md)、[P3/P4 验收](docs/P3-P4-ACCEPTANCE.md)、[可靠性 P0](docs/RELIABILITY-P0.md)、[可靠性 P1](docs/RELIABILITY-P1.md)、[记忆审计](docs/MEMORY-AUDIT.md) |
| API 与迁移 | [契约](docs/contract/)、[Web 迁移](docs/migration-web/)、[数据库迁移](docs/migrations/) |

阅读设计稿时区分目标、当前实现和历史测试结论。V2 与 AgentWorkbench 是独立仓库，不能将另一个仓库的进度自动视为本仓已实现。
