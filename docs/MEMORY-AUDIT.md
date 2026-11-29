# 本地记忆与上下文管理审计

审计时间：2026-11-30

代码基线：`main`，包含可靠性 P0、Task 实体与本地记忆基础实现
审计方式：代码逐项核对 + 真实模型端到端证据；单元测试不作为端到端结论。

## 一、结论摘要

当前版本已具备：

- 会话短期上下文：官方 `SqliteConversationStore`；
- 会话长期记忆：官方 `Memory(SqliteMemoryStore)`，默认关闭；
- 自动上下文压缩：官方 `TieredCompaction`；
- 项目记忆：`MemoryService`，`project-<project_id>/workbench/MEMORY.md`，每次运行注入；
- 共享任务记忆：`task-<task_id>/workbench/MEMORY.md`，每轮完成自动追加交接摘要，并注入同 Task 的后续运行；
- 跨模型上下文：同一 `session_id` 的历史和项目/任务记忆不随模型配置切换而丢失；
- 记忆管理 UI：查看、编辑、删除、按项目/会话/任务范围选择。

仍未具备：

- 记忆权限模型（当前为本机单用户，依赖 Windows 账户）；
- 记忆 TTL、来源置信度、冲突检测、过期清理；
- 项目实体表与多项目隔离（当前项目 ID 来自 settings，默认 `default`）；
- 手动压缩/重置上下文与压缩事件留档；
- 向量检索；当前为 SQLite 存储 + Harness 注入 + 直接读取。

## 二、实现矩阵

| 能力 | 状态 | 实现位置 | 证据级别 |
|---|---|---|---|
| 会话短期上下文 | 已实现 | `runtime/conversation.py`、`SqliteConversationStore` | P0/P4/网络验收真实多轮 |
| 会话长期记忆 | 已实现，默认关闭 | `runtime/agent_builder.py`、`Memory(SqliteMemoryStore)` | 代码核对；命名空间已修正为合法路径 |
| 项目记忆 | 已实现 | `runtime/memory.py`、`agent_builder.py` | 真实 DeepSeek 召回 `IRONWOOD` |
| 共享任务记忆 | 已实现 | `runtime/memory.py`、`session_worker.py` | 真实跨模型上下文 + 注入预览 |
| 跨模型上下文 | 已实现 | `update_session`、`SqliteConversationStore`、`MemoryService` | 真实 DeepSeek→Ark 返回 `IRONWOOD SESSION-TOKEN-55` |
| 记忆查看/编辑/删除 | 已实现 | `ui/memory_dialog.py`、`AppService` | UI 导入 + 服务层测试 |
| 自动压缩 | 已实现 | `TieredCompaction` | 代码核对；未单独验收压缩质量 |
| 手动压缩/重置 | 未实现 | `ConversationManager.reset` 未接入 | 代码核对 |
| 压缩可观测性 | 未实现 | 无压缩事件 | 代码核对 |

## 三、命名空间与存储

- 数据库：`%LOCALAPPDATA%\AgentWorkbench\data\memory\memory.db`。
- 官方路径规则：`<namespace>/<agent_name>/<file>`，路径段不能包含 `:` 等非法字符。
- 项目：`project-<project_id>/workbench/MEMORY.md`；
- 共享任务：`task-<task_id>/workbench/MEMORY.md`；
- 会话：`session-<session_id>/workbench/MEMORY.md`。
- 项目 ID 当前从 `settings.project_id` 读取，默认 `default`；尚未建立独立 `projects` 表。
- 所有写入通过官方 `SqliteMemoryStore.write_with_metadata`，保留版本号与写入元数据（`updated_by`、`scope`、`task_id`）。

重要修正：旧实现使用 `namespace=session:{id}`，官方路径校验会拒绝冒号，导致会话长期记忆实际不可写。本轮改为 `session-{id}`，并补充测试。

## 四、注入与交接

- 每轮 `_run_agent` 读取项目记忆和当前 Task 的共享记忆，拼成 `<project-and-shared-memory>` 指令块；会话记忆仍由官方 `Memory` capability 注入。
- 每轮完成后，若 turn 属于 Task，`append_task_handoff` 把输出摘要写入 `task-<task_id>/workbench/MEMORY.md`，上限 8,000 字符，保留最近内容。
- 同一个 Task 可包含多个会话、多个 Turn、多次 Delivery；投递接收方在后续 turn 中会获得共享任务记忆。
- 注入内容视为背景，当前工具结果和用户指令优先；不会把记忆当作事实来源强制覆盖。

## 五、跨模型上下文

- `ApplicationService.update_session` 只在会话空闲/失败时允许切换模型；切换更新 `model_snapshot`，保留 `session_id`、历史数据库和记忆 scope。
- 真实验收：DeepSeek 写入项目记忆和会话口令，切到火山 Ark 后仍返回 `IRONWOOD SESSION-TOKEN-55`。
- 未做窗口重估：新模型上下文窗口更小时，仍依赖 Harness 压缩；没有切换前提示。
- 未做工具 schema 兼容检查：旧历史中的工具调用名可能不被新模型理解。

## 六、权限与管理

- 当前为本地单用户工作台，记忆读写权限由本机 Windows 账户与项目目录权限控制；没有应用内多用户 ACL。
- UI 提供按范围查看/编辑/删除；删除为物理删除，操作不可撤销。
- 没有审计日志记录“谁在何时读了哪条记忆”；只有写入元数据。
- 多用户/团队共享需要后续引入项目成员与记忆 ACL，本轮不实现。

## 七、未完成与下一步

| 优先级 | 缺口 | 下一步 |
|---|---|---|
| P1 | 手动压缩/重置 | 服务层 `compact(session_id)`、`reset_context`，UI 二次确认，保留原始审计 |
| P1 | 压缩可观测 | 记录压缩前后 token、保留消息数、摘要 hash 到 `execution_events` |
| P1 | 记忆质量 | 增加来源 turn、confidence、last_used_at、expires_at；冲突提示 |
| P2 | 项目实体 | `projects` 表、项目成员、项目切换 UI，替代 settings 单值 |
| P2 | 权限 | 项目级读/写/删除 ACL；共享记忆撤销 |
| P2 | 检索 | 在 SQLite 之上做 FTS/关键词检索；向量检索另行评估 |

## 八、证据

- `artifacts/acceptance/p1_memory.json`：项目记忆召回、跨模型上下文、共享任务记忆注入。
- `tests/test_memory.py`：项目/任务记忆写入、读取、上下文拼接、删除。
- `docs/RELIABILITY-P0.md`：强杀、网络故障、Task/外部副作用。
- `runtime/memory.py`、`ui/memory_dialog.py`、`application/service.py`。
