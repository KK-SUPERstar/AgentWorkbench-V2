# V3.0 架构审计 — AgentWorkbench 核心业务实体与会话隔离

> 分支 `task/v3-backend-20261202`（基线 execution-control）。审计范围：全部实体、表、
> Repository、Service、API、事件、Runtime、SDK 会话映射。**审计先行，禁止未审计改库。**

## 一、字段归属清单（现状 vs 目标）

### Agent（员工）
| 现状字段 | 目标 | 判定 |
|---|---|---|
| id/name/role/description/system_prompt/model_config_id/adapter_type/tool_policy/permissions | 一致 | ✅ |
| default_workspace | 一致（已存在） | ✅ |
| enabled/archived | enabled 一致；archived≈enabled | 🔶 合并语义 |
| **缺失** avatar/skill_ids/memory_scope_id(已有列)/default_budget_policy | 需补 | ❌ |
| 未持有任务状态 | 现状无运行态字段 | ✅ 合规 |

### Session（任务会话）
| 现状 | 目标 | 判定 |
|---|---|---|
| agent_id + agent_snapshot_json | 一致（员工快照，非耦合） | ✅ |
| workspace_path 可空 | 任务会话**必须显式工作区**（写/终端权限已有约束，读-only 可空） | 🔶 G03 部分合规 |
| context 隔离 | **缺失 context_kind**——普通/群组成员/日常对话共用一张 sessions 表且无类型标记 | ❌ G06 |
| model_history | ConversationManager 以 session_id 为 Pydantic AI native conversation 键 | ❌ G07 风险（见三） |

### Group / GroupMember（**核心违规**）
| 现状 | 目标 | 判定 |
|---|---|---|
| group_members(session_id) | **必须 agent_id** | ❌ G02 违规 |
| create_group(member_session_ids) | 成员=员工 | ❌ 违规入口 |
| 群组接力在**成员自己的任务会话**里执行（relay 投递到 member session） | 成员执行须在**群组会话的专属执行上下文** | ❌ G05/G07 违规 |
| create_group 时 `session.workspace_path = workspace_path` **改写任务会话工作区** | 不得污染成员任务会话 | ❌ G12 违规 |
| 群组消息 conversations(type='group', ref_id=group_id) | 群组会话应 per group_session | 🔶 半合规 |

### Direct Chat（日常对话）
- 现状：直接复用 sessions（无类型标记）+ workspace 默认 agent.default_workspace ✅ 行为合规但**无显式实体/类型** → V3 补 context_kind='direct'。

## 二、ER（现状 → 目标）

```
现状:  agents 1───* sessions 1───* turns
       group_members(group_id, session_id)  ← 违规：直接绑任务会话
       agent_groups.workspace_path（群组级）

目标:  agents 1───* execution_contexts(session 行, context_kind)
       agents 1───* group_members(group_id, agent_id, role, sequence)
       group_sessions 1───* member_contexts(执行上下文, workspace=群/会话工作区)
       conversations(type ∈ direct|task|group, ref_id=上下文锚点)
```

## 三、消息读写链路与 SDK 隔离（关键证据）

1. **消息写**：用户消息 → sessions.messages；群组消息 → conversations(type='group', ref_id=group_id)（R3-MSG 已隔离容器 ✅）
2. **模型上下文**：`ExecutionPipeline.run_agent` → `conversations.load(session.id)`（**Pydantic AI native conversation 以 session.id 为键**）
   - **违规链**：群组接力把投递投给成员任务会话 → 成员在自己任务会话里执行 → **群组输出进入该员工任务会话的模型历史** → 员工下次任务会话调用时 SDK 历史串线（G05+G07 双违规）
3. **取消信号**：worker 级（每 session 独立）✅ G08 合规（本就不共享 worker）
4. **预算**：Execution Control Plane 账户按 task 归属；群组 relay 的 task 归属=协作 task ✅ 基本合规（G10 需群组会话级累计校验）

## 四、SDK 原生会话绑定（G06/G07）

`SqliteConversationStore` 键 = session_id。**修复**：成员执行上下文必须是独立 session 行
（群组创建时为每个成员建**群组成员上下文会话**，workspace 绑定群组/群组会话），
任务会话与群组上下文永不共用 conversation 键。

## 五、数据迁移方案（Migration 18，增量保历史）

1. `group_members` ADD agent_id（旧行从成员会话回填 agent_id，迁移脚本可推导；
   无法推导的进 `pending_review`，**不删不伪造**）
2. 新增 `group_sessions`（群组会话实体：group_id/title/objective/workspace/status/round）
3. `sessions` ADD context_kind（direct|task|group_member，旧行='task'）
4. legacy groups（不迁移）：保留旧路径兼容（成员仍可会话锚定，`agent_id` 为空 + is_legacy 标记），
   新群组走 agent 锚定路径
5. conversations.type 语义扩展：group 会话用 ref_id=group_session_id

## 六、前后端契约（冻结）

- 群组创建 API：`POST /api/groups {name, objective, member_agent_ids[], workspace_id, ...}`（V3 主路径）
  旧 `member_session_ids` 保留为 internal legacy 兼容（feature-parity 登记）
- 会话创建：`POST /api/sessions {agent_id*, workspace_path*}`（工作区强制校验服务端）
- 响应新增：`context_kind`、`group_session_id`、conversation 上下文字段
- 事件不变（execution.* 已冻结）

## 七、已确认缺陷清单

| # | 缺陷 | 门禁 |
|---|---|---|
| D1 | 群组成员绑 session 而非 agent | G02 |
| D2 | 群组执行污染成员任务会话的 SDK 模型历史 | G05/G07 |
| D3 | 创建群组改写成员任务会话 workspace | G12 |
| D4 | session 无 context_kind，三类会话无显式隔离标记 | G06 |
| D5 | Agent 缺 avatar/skill_ids/default_budget_policy 字段 | 实体补全 |
| D6 | 群组成员执行工作的区未按群组绑定（仅文本消息隔离） | G03 |

## 八、现有功能保留清单（禁止破坏）

Agent CRUD/pause/resume、Task 生命周期+预算、R3 群组接力（旧数据）、R3-MSG 统一消息、
Execution Control Plane（H1.1–H4）、生命周期解耦、WS/事件体系、Flutter API 兼容。