# 多 Agent 群组会话设计与实施方案

> 状态：设计定稿（2026-12-01）。事实源：`PROGRESS.md` + 本文件。
> 约束：复用 CollaborationService / SessionService / SessionWorker / TurnLifecycle /
> ExecutionPipeline / EventBus / DurableMessageBus；不重建 Runtime、工具执行器、
> Turn 状态机与资源调度器。第一版确定性发言顺序，无大模型主持人。

## 1. 目标与非目标

目标（第一阶段）：

- 群组创建、编辑、归档、删除；成员添加/移除/排序；角色配置。
- 共享工作区绑定；统一公开消息流；自动轮流接力；手动发言；@指定成员。
- 用户实时输入（优先调度）；开始/暂停/继续/停止；最大轮次；预算限制；异常处理。
- Flutter 同步：独立导航入口、群组列表、创建界面、成员管理、发言顺序调整、
  共享聊天界面、流式输出、轮次进度、控制开关、历史回放、异常反馈。

非目标（本阶段不做）：

- 大模型主持人（Group Moderator LLM）、Task Planner 依赖（R3/H4 仍冻结）。
- 工作组（Workgroup）与自动化工作流（它们基于群组扩展，见 §7）。
- Web/Codex Agent 作为群组发言成员的产品化验收（机制已存在，仍按单会话边界）。

## 2. 可复用能力审计结论

| 现有能力 | 位置 | 群组如何复用 |
|---|---|---|
| Collaboration（relay 模式 + 有向边） | `runtime/manager.on_turn_completed` | 群组内部持有一个 `mode=relay` 的协作作为执行与投递载体 |
| DurableMessageBus | `messaging/bus.py` | Agent→Agent 投递、幂等键、claim/completed/uncertain、唤醒 |
| SessionWorker | `runtime/session_worker.py` | 每成员独立 Session、独立模型/提示词/权限/工作区（天然满足） |
| Task + 预算 | `runtime/budget.py`、`collaboration_ops.start_collaboration` | 群组绑定一个 Task，四类硬上限沿用，人工 `force_budget` 才能继续 |
| EventBus + EventLog | `runtime/events.py`、`storage/event_log.py` | 群组事件先落库再分发（critical） |
| REST + WS | `api/routers/*`、`api/events.py` | 新增 groups 路由；WS 事件自动扇出 |
| Flutter shell/store | `frontend/lib/core/*` | 新增群组页与 store 方法，真实 API 调用 |

结论：群组 = **协作之上的薄控制器**。不新建 Runtime，不新建 Turn 状态机，
不改 SessionWorker 串行语义（同一 Session 同一时刻一个轮次，跨成员并行由
`max_concurrent_inference` 限制）。

## 3. 数据模型（Migration 13）

```sql
CREATE TABLE IF NOT EXISTS agent_groups (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  objective TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active',        -- active | archived
  workspace_path TEXT,                           -- 共享工作区（可选）
  speak_policy TEXT NOT NULL DEFAULT 'round_robin',  -- round_robin | by_member
  max_rounds INTEGER NOT NULL DEFAULT 0,         -- 0 = 不限
  auto_relay INTEGER NOT NULL DEFAULT 1,
  collaboration_id TEXT,                         -- 载体协作（relay）
  task_id TEXT,
  ended_reason TEXT,
  created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS group_members (
  group_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'member',            -- user | speaker | reviewer | ...
  speak_order INTEGER NOT NULL DEFAULT 0,
  joined_at TEXT,
  PRIMARY KEY (group_id, session_id)
);
```

- 会话仍是唯一执行单元；`group_members` 只是群组的成员目录与发言顺序。
- 公开消息流 = 各成员 Session 的 `messages`（`kind='collaboration'` 的投递消息 +
  用户消息），`GET /groups/{id}/messages` 按时间聚合输出，附带发送者身份。
- 上下文游标 = 协作 `deliveries` 的 `chain_depth` + `trace_id`，投递幂等键沿用
  `deliveries` 唯一约束（`delivery_id` 随机 + `(collaboration_id, sender, recipient,
  source_turn_id)` 语义去重由调用方保证，见 §5）。

## 4. 群组控制器（GroupOpsMixin，挂入 RuntimeManager）

文件：`src/agent_workbench/runtime/group_ops.py`。

### 4.1 生命周期

- `create_group(name, objective, member_session_ids, workspace_path, roles, max_rounds, budget)`
  1. 校验：≥2 个成员会话、全部存在且未归档、名称非空。
  2. 创建 `Collaboration(mode='relay', direction='one_way')` + Task（预算沿用协作链）。
  3. 写入 `agent_groups` 与 `group_members`（按 speak_order）。
  4. 建边：按发言顺序建链 A→B→…→A（循环边仅当 auto_relay 且成员≥2；最后一棒
     由控制器在 `on_turn_completed` 里按游标推进，不依赖静态环边）。
  5. `ensure_worker` 全部成员；emit `group`(status=created)。
- `update_group`：名称/目标/发言策略/最大轮次/自动接力开关/预算；运行中只允许
  安全字段（目标、策略、轮次上限），名称与成员变更要求无进行中轮次。
- `archive_group`：协作 ended、任务 completed、成员会话保留（不删会话）。
- `delete_group`：归档语义 + 清理成员行（会话本身不动）。
- `add_member` / `remove_member`：重建链边；移除时若该会话正持有轮次则拒绝。
- `reorder_members(group_id, ordered_session_ids)`：更新 speak_order 并重建边。

### 4.2 接力推进（核心，确定性轮转）

`on_turn_completed` 增加分支：若 `turn.collaboration_id` 属于某群组且
`auto_relay`，则：

1. 仅 `TurnStatus.COMPLETED` 触发（failed/interrupted/cancelled/uncertain 一律
   不接力 —— 失败恢复由用户决定）。
2. 输出为空不接力（沿用现有规则）。
3. 计算下一发言者：`speak_order` 中当前发言者的后继（跳过 user 角色成员、
   已归档/删除会话）；无后继则回绕到第一个 speaker；回绕一圈回到自己时
   （单 speaker 群组）停止并置 `ended_reason='max_rounds_or_single_speaker'`。
4. `max_rounds`：以群组投递数计，超过上限停止并 ended。
5. 投递：`bus.enqueue(...)`，body = 本轮公开输出 + 群组上下文头
   （目标、上一轮发送者、轮次序号），保证下一 Agent 拿到可继续执行的上下文。
6. 幂等：同一 `source_turn_id` 只投递一次（控制器用内存集合 + 数据库
   `deliveries.source_turn_id` 唯一索引兜底，重启后按已存在投递跳过）。
7. 禁止自触发：目标永远 != 当前发言者；单成员群组不建边。
8. 多完成事件去重：`on_turn_completed` 由 TurnLifecycle 单点调用，
   `finalizer` 有 `_finalized_turn_ids` 幂等集合，重复 finalize 不会二次进入。

### 4.3 用户消息与 @指定成员

- `send_group_message(group_id, sender_session_id, text, mention_session_ids)`
  - 用户消息写入发送者 Session 的消息流（`role=user`），并进入群组公开流。
  - 无 @：投递给**下一发言者**（优先调度：用户输入在下一安全执行边界优先处理，
    即插到该成员队列最前）。
  - 有 @：只投递给被 @ 的成员；其余成员只看到公开流（不触发轮次）。
  - 用户始终在群组中：发送者通常是用户所在会话（role=user 的成员）。
- 暂停自动接力 ≠ 取消当前执行：`pause_group` 只置协作 paused（已有轮次跑完），
  `stop_group` 才取消当前轮次并 ended。

### 4.4 预算与异常

- 预算沿用 Task：Token/模型调用/工具调用/墙钟四类；超限自动暂停群组
  （`check_task_budget` 已联动 `pause_collaboration`）。
- 异常：轮次 failed/interrupted 不接力；投递 uncertain 需人工核验（沿用
  recovery 链路）；群组 ended 原因写 `ended_reason` 与协作 ended_reason。

### 4.5 重启恢复

- 进程重启：`runtime.start()` 的 `scan_pending` 唤醒有待投递的成员；
  `bus.recover_startup()` 把 running/claimed 投递降级为 uncertain 或重排队；
  群组控制器在 `on_turn_completed` 幂等集合为空（内存），投递去重靠数据库
  `deliveries` 已存在判定 → 不会重复消费历史消息。
- 群组行持久化：重启后 `GET /groups` 仍可见，进行中的接力由 pending 投递续跑。

## 5. REST API（`api/routers/groups.py`）

| 方法 | 路径 | 用途 | 分类 |
|---|---|---|---|
| GET | /groups | 群组列表 | status |
| POST | /groups | 创建群组 | user_action |
| GET | /groups/{id} | 群组详情（成员/进度/策略） | status |
| PATCH | /groups/{id} | 编辑（名称/目标/策略/轮次/自动接力） | configuration |
| POST | /groups/{id}/archive | 归档 | user_action |
| DELETE | /groups/{id} | 删除 | user_action |
| POST | /groups/{id}/members | 添加成员 | configuration |
| DELETE | /groups/{id}/members/{sid} | 移除成员 | configuration |
| PATCH | /groups/{id}/members/{sid} | 角色/发言顺序 | configuration |
| POST | /groups/{id}/speak-order | 调整发言顺序 | configuration |
| POST | /groups/{id}/workspace | 绑定共享工作区 | user_action |
| POST | /groups/{id}/messages | 用户消息（可 @） | user_action |
| GET | /groups/{id}/messages | 公开消息流（历史回放） | status |
| POST | /groups/{id}/start | 开始接力 | user_action |
| POST | /groups/{id}/pause | 暂停自动接力 | user_action |
| POST | /groups/{id}/resume | 继续 | user_action |
| POST | /groups/{id}/stop | 停止（取消当前执行） | user_action |
| GET | /groups/{id}/progress | 轮次进度/预算 | status |

事件目录新增 `group`（critical, source_of_truth）；WS 事件自动扇出到已订阅
session 的客户端；前端订阅全部 kind（见 §6）。

## 6. Flutter 客户端

- `frontend/lib/core/models.dart`：`GroupModel`、`GroupMemberModel`。
- `frontend/lib/core/api_client.dart`：上述 17 条路由的 typed 方法。
- `frontend/lib/core/app_store.dart`：
  - `groups`、`selectedGroupId`、`groupEvents`（群组分节消息流）。
  - `loadGroups` / `selectGroup` / `createGroup` / `sendGroupMessage`（带 @ 解析）/
    `startGroup` / `pauseGroup` / `resumeGroup` / `stopGroup` / 成员管理 /
    `reorderSpeakers` / `setGroupWorkspace`。
  - WS 事件：`group`（created/started/relay/stopped/archived/ended）→ 刷新群组
    与进度；`turn_started/turn_finished/delivery` 仍按 session 聚合到成员行。
- `frontend/lib/ui/pages/groups_page.dart`：
  - 群组列表（状态、成员数、当前发言者、轮次进度）。
  - 创建群组界面（选 ≥2 会话、角色、发言顺序、共享工作区、最大轮次、自动接力开关）。
  - 群组详情：共享聊天界面（消息气泡带成员身份标识）、@成员输入、
    流式输出（复用 live turn）、当前执行状态、轮次进度条、
    开始/暂停/继续/停止、自动接力开关、成员管理（添加/移除/角色/排序）、
    历史回放（GET messages）、异常反馈（错误卡片）。
- `frontend/lib/ui/shell.dart`：导航入口「群组」插入 Rail（index 6），设置移到 7；
  命令面板与快捷键同步更新。
- Widget 测试：`frontend/test/group_chat_test.dart` —— 真实 HTTP（MockClient）
  验证创建群组、发送消息（@）、暂停/继续、成员列表渲染。

## 7. 与 R2/R3/H4 的依赖关系

- R2-G1～G11、R2.6：既有技术债保留不动；本方案不删除、不掩盖、不虚假冻结。
- R3 Scheduler：群组的「下一发言者」目前是确定性轮转；R3 落地后可在
  `GroupOpsMixin._next_speaker` 注入调度策略，接口不变。
- H4 Task Planner：群组创建接受 `objective`；Task Planner 完成后可自动生成
  群组初始任务与角色，不改数据模型。
- Workgroup / 自动化工作流：`agent_groups` 是其容器扩展点（`workspace_path`
  与 `memory_scope='collaboration'` 已预留）。

## 8. 验收口径（真实执行）

`scripts/acceptance_group_relay.py`：真实后端进程 + 两个真实 API Agent
（DeepSeek/Ark 或本地 fake OpenAI 流端点——**模型端点必须真实可达**）+ 一名用户会话：

1. 创建群组（2 Agent + 用户）→ start → ≥5 轮真实自动接力（每轮真实模型请求）。
2. 中途用户输入 → 影响后续输出（下一发言者收到用户消息）。
3. @指定成员 → 只有被 @ 的成员触发轮次。
4. 暂停 → 自动接力停止（当前轮次跑完）；继续 → 恢复。
5. 停止 → 当前轮次取消、群组 ended。
6. 预算耗尽（max_model_calls=小值）→ 群组暂停；追加预算 → 恢复完成。
7. 异常处理：一轮 failed → 不接力，错误可见。
8. 消息去重：同一完成事件重复投递 → 只有一条 delivery。
9. 断线重连：WS 断开重连 → 事件续传。
10. 程序重启：后端进程重启 → pending 投递续跑，群组状态恢复。
11. 工具权限与工作区边界：成员会话权限/工作区不被群组机制绕过（沿用
    `permission_grants` + workspace_required 校验）。

证据落 `artifacts/acceptance/groups/`。
