# 本地记忆与上下文管理审计

审计时间：2026-11-29  
代码基线：`main`，工作区包含执行事件采集与 P4 修复（提交见本轮 Git 记录）  
审计方式：代码逐项核对 + 已有真实运行证据；本文不把单元测试当作端到端结论。

## 一、结论摘要

当前版本具备“会话级短期上下文 + 可选会话级长期记忆 + 自动上下文压缩”三层能力，但只覆盖单会话。项目记忆、共享记忆、记忆查看/编辑、手动压缩、跨模型上下文迁移均未实现。跨模型切换目前只是换模型并沿用同一会话历史，不做摘要重建或记忆迁移。

| 能力 | 状态 | 实现位置 | 证据级别 |
| --- | --- | --- | --- |
| 会话短期上下文 | 已实现 | `runtime/conversation.py`、`SqliteConversationStore` | 代码核对；P0/P4 真实多轮运行 |
| 会话长期记忆 | 已实现，默认关闭 | `runtime/agent_builder.py`、`Memory(SqliteMemoryStore)` | 代码核对；本轮未单独做召回质量验收 |
| 上下文自动压缩 | 已实现 | `TieredCompaction`、`ClearToolResults`、`SummarizingCompaction` | 代码核对；本轮未单独做压缩前后质量验收 |
| 项目记忆 | 未实现 | — | — |
| 共享记忆 | 未实现 | — | — |
| 跨模型切换 | 部分实现 | `ApplicationService.update_session` | 代码核对；无专门端到端证据 |
| 记忆查看/编辑/删除 UI | 未实现 | 仅创建会话时可勾选“启用长期记忆” | UI 代码核对 |
| 手动压缩/重置上下文 | 未实现 | `ConversationManager.reset` 存在但未接入服务/UI | 代码核对 |
| 压缩可观测性 | 未实现 | 无压缩事件、无 token 前后对比 | 代码核对 |

## 二、逐项状态

### 1. 会话短期上下文

- 每个会话使用独立的 `conversation_id=session_id`，历史由官方 `SqliteConversationStore` 保存，默认文件为 `%LOCALAPPDATA%\AgentWorkbench\data\conversations.db`。
- 历史包含模型消息及工具调用/结果，下一轮按同一 `session_id` 加载；不同会话之间不共享历史。
- 进程重启后，已完成的对话历史可继续加载；P4 重启验收实际验证了“新进程恢复待投递消息并完成一轮真实模型调用”，但没有验证“在途模型轮次续跑”。
- 限制：当前没有上下文 token 估算与发送前预算检查；压缩只在 Harness 认为接近窗口时触发。

### 2. 会话长期记忆

- 仅当 `sessions.memory_enabled=1` 时启用；实现为官方 `Memory(SqliteMemoryStore)`，`namespace=session:{session_id}`，`agent_name=workbench`，`inject_memory=True`。
- 存储文件默认 `%LOCALAPPDATA%\AgentWorkbench\data\memory\memory.db`；与会话历史分库，避免把记忆混进对话记录。
- 记忆按会话隔离；没有项目级命名空间，也没有跨会话检索入口。
- 限制：默认关闭；没有记忆列表、编辑、删除、导出、TTL、来源标注；本轮没有用真实模型验证“写入后跨轮召回”的质量。
- 风险：长期记忆可能保存过期偏好或错误事实，当前没有纠错与失效机制。

### 3. 上下文压缩

- 使用官方 `TieredCompaction`：
  - 第一层 `ClearToolResults(keep_pairs=3)`：保留最近 3 对工具调用/结果，较早工具输出被清除。
  - 第二层 `SummarizingCompaction(keep_messages=12, preserve_first_user_message=True)`：保留最近 12 条消息并保留首条用户消息，其余交给模型摘要。
  - `target_fraction=0.75`，`context_window=max(8000, model_config.context_limit)`。
- 压缩是自动的，没有用户确认；摘要会产生额外模型调用和费用，且可能丢失早期细节。
- 原始消息与工具调用仍保存在 `messages`、`tool_calls` 表，可用于审计，但模型后续只能看到摘要/截断结果。
- 限制：没有压缩事件记录、压缩前后 token 数、摘要内容留档、手动压缩按钮、压缩失败回退策略。

### 4. 项目记忆与共享记忆

- 项目记忆：未实现。当前数据库没有 `project_id`，会话之间没有项目归属，无法按项目检索或复用事实。
- 共享记忆：未实现。协作只通过 `deliveries` 传递显式消息；消息不会自动写入任何一方的长期记忆，也不会形成共享记忆库。
- 当前“协作上下文”只是投递正文 + 协作元数据（`collaboration_id`、`delivery_id`、来源会话），不是记忆层能力。
- 这符合当前 V1.0 的隔离边界，但也是后续多会话协作的主要缺口。

### 5. 跨模型切换

- `ApplicationService.update_session` 仅在会话空闲或失败时允许切换模型；切换时更新 `model_snapshot`，保留 `model_config_id` 与会话 ID。
- 对话历史仍按原 `session_id` 保存在 `conversations.db`；`Memory` 命名空间也不变，因此新模型会继承旧模型的全部历史与记忆。
- 没有上下文窗口重新评估、没有历史摘要重建、没有工具 schema 兼容处理、没有“切换前确认”或“只保留最近 N 轮”的选项。
- 风险：新模型上下文窗口更小时可能超限；旧模型产生的工具调用记录可能包含新模型不认识的工具名；长期记忆中的旧偏好可能被新模型继续使用。

### 6. 上下文隔离与恢复

- 上下文按 `session_id` 隔离；协作消息以显式 user 消息进入接收方历史，不会把发送方完整历史注入。
- 关闭窗口不取消运行；单进程内 worker 常驻。程序重启后：
  - 未开始的 `queued` 投递会恢复并唤醒；
  - 已 `claimed/running` 的投递标记 `uncertain`，不自动重放；
  - 运行中的 turn 标记 interrupted；
  - 已经部分执行的工具不会自动重试，避免重复副作用。
- 限制：没有“从最后一个安全消息继续”的半轮恢复；用户需要重新发起。

## 三、缺失项与后续开发计划

| 优先级 | 缺失项 | 目标 | 建议实现 | 验收口径 |
| --- | --- | --- | --- | --- |
| P1 | 记忆可管理 | 用户能看见、纠正、删除记忆 | 会话设置增加记忆列表/删除/清空；记录来源 turn_id | 真实模型写入后，用户删除，下一轮不再召回 |
| P1 | 压缩可观测 | 能解释“为什么忘了” | 记录 `compaction` 执行事件：前/后 token、保留消息数、摘要 hash | 长会话触发压缩后，事件表可查 |
| P1 | 跨模型切换策略 | 避免窗口/工具不兼容 | 切换时重新估算 token；提供“保留全部/摘要/仅最近 N 轮”；工具 schema 变化提示 | 两个不同窗口模型切换后均能继续 |
| P2 | 项目记忆 | 同一项目多会话复用事实 | 新增 `projects`、`project_memory`，命名空间 `project:{id}`，显式开关 | A 会话写入，B 会话按项目检索到，其他项目不可见 |
| P2 | 共享记忆 | 协作会话共享经批准的事实 | 独立 `shared_memory` 命名空间 + 来源/权限/过期；只允许显式写入 | 未授权会话不可读；撤销共享后不可读 |
| P2 | 手动压缩/重置 | 用户可控上下文 | 服务层 `compact(session_id)`、`reset_context(session_id)` + UI 二次确认 | 手动压缩后 token 下降且原始审计保留 |
| P3 | 记忆质量评估 | 防止错误记忆固化 | 记忆条目增加 confidence、last_used_at、expires_at；冲突检测 | 过期/低置信记忆不注入 |

## 四、明确不在当前实现内的能力

- 不做跨会话自动记忆共享。
- 不做云端记忆同步。
- 不做向量数据库检索（当前只有 SQLite 存储与 Harness 的记忆注入）。
- 不在 V1.0 引入独立记忆服务或后台进程。

## 五、证据与限制

- 代码证据：`runtime/agent_builder.py`、`runtime/conversation.py`、`application/service.py`、`config.py`、`storage/migrations.py`。
- 运行证据：P0 `artifacts/p0/p0-verification.json`；P4 `artifacts/acceptance/p4_restart.json`、`p4_idle.json`。
- 本文的“已实现”指代码路径存在且可运行，不等同于记忆召回质量、压缩质量已验收；相关缺口已列入上表。
