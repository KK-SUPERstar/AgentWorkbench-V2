# AgentWorkbench Session-Centric 架构审计与增量改造方案

- 状态：**审计完成；六项决策已于 2026-11-30 确认。本文保留审计过程；最终决策与多协作设计见 `docs/ADR-SESSION-CENTRIC.md`。第 10 节“第一阶段只允许一个 active 协作”的建议已被否决。**
- 日期：2026-11-30
- 范围：`G:\AgentWorkbench` 当前工作树（Migration 5，P6–P9 未提交改动并存）
- 目标：把产品抽象从“Session 即 Agent”改为“Agent 是可复用配置，Session 是运行与通信主体”；先审计，再按阶段增量落地。

---

## 0. 结论摘要

1. **通信层实际上已经是 Session-Centric。** `collaborations`、`collaboration_members`、`collaboration_edges`、`deliveries`、`turns`、`messages`、`tool_calls`、`RuntimeManager.workers`、`EventBus`、`CollaborationSignalHub` 全部使用 `session_id`，没有任何通信表使用 `agent_id`。不需要重写通信拓扑，也不需要把现有外键改成 Agent。
2. **真正缺的是两层：Agent 配置层与会话级长期订阅层。** 当前 `Session` 同时承担配置载体、运行实例、上下文边界、UI 主对象和通信节点；没有 `Agent` 实体，也没有可恢复的事件订阅/游标/收件箱。
3. **最小增量方向已经明确：** 新增 `AgentProfile` 资源表；`Session` 增加 `agent_id`、创建时 `agent_snapshot` 和会话级 override；现有 Session 记录回填为 legacy Agent，不破坏旧数据。
4. **长期订阅不改造 `EventBus` 为消息总线。** 保留进程内 EventBus 做 UI/审计 fan-out；新增持久化 `session_events` 事件日志、`session_subscriptions` 订阅、`session_inbox` 收件箱。`observe` 只记录/展示，`wake` 才在策略允许时生成受控 Turn；继续复用 `SessionWorker` 串行队列和 SQLite。
5. ~~**第一阶段不建议放开“同一 Session 同时参加多个 active 协作”。**~~ **（已否决：见 ADR §1.4 与 §3.5；多协作是目标能力，不是后续开关。）** 原判断依据：现有 `active_for_session()` 明确限制一个 Session 只有一个 running/paused 协作。先把“一个协作内支持任意有向图（单向、双向、广播、循环）”做完整；多协作并行作为后续显式开关，避免状态归属和 UI 语义混乱。
6. **现有 `deliveries` 不是要替代的对象。** 它继续承担 Agent 间消息投递与“投递后唤醒一次模型”；新的 `session_inbox` 只承担控制面事件，不复制消息总线语义。

---

## 1. 审计方法与证据

### 1.1 已审计文件

| 层 | 文件 |
|---|---|
| 领域实体 | `src/agent_workbench/domain/entities.py` |
| 数据库 | `src/agent_workbench/storage/migrations.py`、`storage/repositories.py` |
| 应用服务 | `src/agent_workbench/application/service.py` |
| Runtime | `runtime/manager.py`、`runtime/session_worker.py`、`runtime/agent_builder.py` |
| 事件 | `runtime/events.py`、`runtime/execution_recorder.py`、`runtime/signal_hub.py` |
| 消息 | `messaging/bus.py` |
| UI | `ui/main_window_v2.py`、`ui/dialogs_v2.py`、`ui/topology_v2.py`、`ui/pages_v2.py`、`ui/components.py`、`ui/i18n.py` |
| 既有设计 | `docs/ARCHITECTURE-V2.md`、`docs/SIGNAL-HUB.md`、`PROGRESS.md` |
| 现有测试 | `tests/`，当前基线 **75 passed** |

### 1.2 真实数据库快照（只读）

数据库：`C:\Users\admin\AppData\Local\AgentWorkbench\data\workbench.db`

| 表 | 行数 |
|---|---:|
| `sessions` | 6 |
| `collaborations` | 1 |
| `collaboration_members` | 2 |
| `collaboration_edges` | 2 |
| `deliveries` | 0 |
| `turns` | 8 |
| `messages` | 21 |
| `tasks` | 1 |
| `execution_events` | 276 |

样例数据确认：`sessions` 没有 `agent_id` 字段；两个“桌面 Agent A/B”是两条独立 Session，只是模型和提示词相同；`collaboration_edges` 的两端都是 `sess_...`，不是 Agent ID。

---

## 2. 当前实体关系

### 2.1 当前 ER 图

```mermaid
erDiagram
    model_configs ||--o{ sessions : "model_config_id"
    sessions ||--o{ turns : "session_id"
    sessions ||--o{ messages : "session_id"
    sessions ||--o{ tool_calls : "session_id"
    sessions ||--o{ collaboration_members : "session_id"
    collaborations ||--o{ collaboration_members : "collaboration_id"
    sessions ||--o{ collaboration_edges : "source/target_session_id"
    collaborations ||--o{ collaboration_edges : "collaboration_id"
    collaborations ||--o{ deliveries : "collaboration_id"
    sessions ||--o{ deliveries : "sender/recipient_session_id"
    tasks ||--o{ task_sessions : "task_id"
    sessions ||--o{ task_sessions : "session_id"
    tasks ||--o{ collaborations : "task_id"
    tasks ||--o{ turns : "task_id"
    tasks ||--o{ deliveries : "task_id"
```

### 2.2 关键字段事实

| 实体 | 当前关键字段 | 说明 |
|---|---|---|
| `sessions` | `id/name/model_config_id/model_snapshot_json/workspace_path/system_prompt/permissions_json/memory_enabled/status/archived/adapter_type` | Session 同时是配置、运行、上下文和 UI 主对象；没有 `agent_id` |
| `collaborations` | `initiator_session_id/partner_session_id/direction/mode/status/max_deliveries/delivery_count/task_id` | 协作仍然用 Session ID 标识成员 |
| `collaboration_members` | `collaboration_id/session_id/role` | 成员是 Session，不是 Agent |
| `collaboration_edges` | `collaboration_id/source_session_id/target_session_id/forward_mode` | 有向边两端都是 Session；`forward_mode` 当前未被 Runtime 使用 |
| `deliveries` | `collaboration_id/source_turn_id/sender_session_id/recipient_session_id/body/status/attempt_count` | 唯一键 `(collaboration_id, source_turn_id, recipient_session_id)`；是 peer 消息队列 |
| `turns` | `session_id/trigger/status/collaboration_id/source_delivery_id/task_id` | 一次模型推理；已具备 `trigger` 字段 |
| `tasks` | `owner_session_id/status/budget/progress/acceptance` | Task 可关联多个 Session，但 owner 是 Session |

### 2.3 当前运行链路

```text
UI 点击“新建 Agent”
  -> NewAgentDialog._save()
  -> AppService.create_session(...)
  -> Repository.sessions.create(...)
  -> RuntimeManager.ensure_worker(session_id)
  -> SessionWorker(session_id) 独立串行队列
```

`AppService.create_session` 直接接收 `model_config_id/system_prompt/permissions/workspace/adapter_type`，没有 Agent 配置复制或模板解析逻辑。UI 的“新建 Agent”实际创建的是 Session。

---

## 3. 通信拓扑到底绑定谁

### 3.1 结论：绑定 `session_id`，不是 `agent_id`

| 位置 | 实际标识 |
|---|---|
| `collaborations.initiator_session_id / partner_session_id` | Session |
| `collaboration_members.session_id` | Session |
| `collaboration_edges.source_session_id / target_session_id` | Session |
| `deliveries.sender_session_id / recipient_session_id` | Session |
| `turns.session_id` | Session |
| `messages.session_id` | Session |
| `tool_calls.session_id` | Session |
| `tasks.owner_session_id`、`task_sessions.session_id` | Session |
| `RuntimeManager.workers` | `dict[session_id, SessionWorker]` |
| `EventBus` 事件 | `event.session_id` |
| `CollaborationSignalHub` 的成员/快照/权限 | Session |

因此：

- 不需要新增“Agent 通信边”，也不需要把 `collaboration_edges` 改成 `agent_id`。
- 同一个 Agent 即使创建多个 Session，拓扑上也是多个独立 Session 节点；它们可以有各自不同的边、协作、状态和上下文。
- Agent 是“配置模板/角色”，不能成为运行时状态主体；否则同一个 Agent 的多个会话会争抢一个状态和队列。

### 3.2 当前拓扑能力的真实边界

已有能力：

- `RuntimeManager.start_collaboration` 已接受 `member_session_ids` 和显式 `edges`，数据模型支持 N 个 Session 和任意有向边。
- `on_turn_completed` 在 relay 模式下按 `collaboration_edges.targets` 逐个 `bus.enqueue`，因此“多条出边=广播、成环=循环”在底层已经具备。
- `deliveries` 有唯一键、`max_deliveries`、`attempt_count` 和状态机，具备基本去重/预算/恢复能力。

当前缺口：

1. UI 的 `ConnectDialog` 只创建两两连接，固定传 `member_session_ids=[source_id, target_id]`，没有多选成员、边列表或循环提示。
2. 多会话双向协作必须显式提供 edges；否则 `start_collaboration` 拒绝。当前 UI 不会构造这种图。
3. `collaboration_edges.forward_mode` 存在但 Runtime 未使用；`mode/direction` 仍是协作级字段，不能表达“每条边不同的转发策略”。
4. `active_for_session()` 拒绝任何已有一个 running/paused 协作的 Session 再加入另一个协作，所以“一个 Session 同时挂多个独立协作”当前不成立。
5. `get_peer_status` 和 `SignalHub.snapshot()` 是一次性/快照查询，不是长期订阅；它们不会在空闲时唤醒模型，也不会持久化游标。

---

## 4. 同一个 Agent 能否创建多个独立 Session

### 4.1 当前状态：产品模型上不能，技术上只能手工复制

- 没有 `agents` 表，没有 `sessions.agent_id`。
- `NewAgentDialog` 名为“新建 Agent”，实际调用 `AppService.create_session`。
- 每次创建都是独立 Session，拥有独立 `id`、会话历史、记忆命名空间、状态和 worker。
- 可以人工填入相同模型/提示词/权限，得到两个“看起来同源”的 Session；但系统不知道它们属于同一个 Agent，无法列出“这个 Agent 的所有会话”，也无法统一改配置或追踪版本。
- 真实数据库中的 `桌面 Agent A/B` 就是这种“同配置复制”，不是 Agent 复用。

### 4.2 目标语义

```text
AgentProfile（可复用配置，无运行状态）
   ├── Session A（独立运行实例、独立上下文、独立拓扑节点）
   ├── Session B（同一 Agent 的另一个实例）
   └── Session C（可覆盖工作区/权限/提示词片段）
```

目标规则：

- **Agent 不运行、不排队、不持有 turn/status/memory 会话历史。**
- 每个 Session 仍然有独立 `SessionWorker`、独立 `turns/messages`、独立 `session-{id}` 记忆。
- 创建 Session 时把 Agent 配置固化为 `agent_snapshot_json`；Agent 后续修改默认不回溯已有 Session，除非用户显式“同步到会话”。
- Session 可有少量 override（建议：工作区、追加提示词、权限收紧、模型覆盖需显式确认）。
- 同一个 Agent 的多个 Session 可以互相建立通信关系，也可以分别与其他 Agent 的 Session 建立关系；关系仍绑定 Session。

---

## 5. 差距分析

| 编号 | 现状 | 差距 | 影响 | 优先级 |
|---|---|---|---|---|
| G1 | `Session` 直接持有模型、提示词、权限、adapter | 没有 Agent 配置实体 | 无法复用角色/能力；配置与运行耦合 | P0 |
| G2 | “新建 Agent”实际创建 Session | 创建流程没有 Agent 选择/快照 | 产品语义错误；无法从同一 Agent 开多个会话 | P0 |
| G3 | 无 `agent_id`、无 Agent 会话列表 | 同一 Agent 多 Session 只能手工复制 | 不能统一管理、升级、审计 | P0 |
| G4 | `EventBus` 仅进程内 fan-out，无过滤/游标/replay | 没有长期事件订阅基础 | 空闲监听、断线恢复、后台触发都不可靠 | P0 |
| G5 | `SignalHub` 只提供当前快照和一次性 `get_peer_status` | 没有持久订阅、事件过滤、收件箱 | 无法“挂机监听”，只能靠模型主动轮询 | P0 |
| G6 | `SessionWorker` 只接受 `user/delivery` 两种 trigger | 没有 `subscription` trigger 和 inbox 消费 | 订阅匹配后无法安全触发模型 | P0 |
| G7 | `active_for_session()` 限制一个 Session 一个活动协作 | 同一 Session 不能并行多个独立协作 | 复杂拓扑/多关系场景受限 | P1 |
| G8 | UI 只支持两两连线；`start_collaboration` 虽支持 edges，UI 不暴露 | 广播/循环/多成员图无法从产品界面创建 | 底层能力产品化不足 | P1 |
| G9 | `collaboration_edges.forward_mode` 未使用 | 不能按边配置 full/summary 等策略 | 所有边行为一致，表达力不足 | P1 |
| G10 | 无订阅循环保护、无 chain depth/wake 配额 | 循环拓扑可能放大模型调用 | 成本和失控风险 | P0（订阅落地前必须有） |
| G11 | `execution_events` 是审计表，查询只按 session/turn/kind | 不是可恢复订阅日志，没有全局 seq/cursor | 无法精确 replay/断点续听 | P0 |
| G12 | `deliveries` claimed/running 崩溃转 `uncertain`，不自动重放 | 订阅侧也没有对应恢复语义 | 断线恢复不完整 | P0 |
| G13 | UI 侧栏标题 “Agents”，列表却是 `session_list` | 信息架构以 Session 冒充 Agent | 用户无法区分配置与实例 | P0 |
| G14 | `Session` 记忆命名空间固定 `session-{id}` | 没有 Agent 级共享记忆策略 | 多会话复用 Agent 时上下文边界不清 | P1 |

### 5.1 不应误判为“要重写”的部分

- `SessionWorker` 的“每 Session 一个串行队列”是正确的，不需要改成每 Agent 一个队列。
- `DurableMessageBus` 的 SQLite `deliveries` 是可靠的 peer 消息队列，不需要替换。
- `SignalHub` 的 session 级快照和授权逻辑可以保留，后续只扩展“按 collaboration 查询”和订阅展示。
- `RuntimeManager.on_turn_completed` 的按出边投递逻辑可以保留，后续补边级策略和循环保护。

---

## 6. 目标实体模型

### 6.1 目标 ER 图

```mermaid
erDiagram
    model_configs ||--o{ agents : "model_config_id"
    agents ||--o{ sessions : "agent_id"
    sessions ||--o{ turns : "session_id"
    sessions ||--o{ messages : "session_id"
    sessions ||--o{ session_subscriptions : "subscriber_session_id"
    sessions ||--o{ session_inbox : "session_id"
    session_subscriptions ||--o{ session_inbox : "subscription_id"
    session_events ||--o{ session_inbox : "event_seq"
    sessions ||--o{ collaboration_members : "session_id"
    collaborations ||--o{ collaboration_members : "collaboration_id"
    sessions ||--o{ collaboration_edges : "source/target_session_id"
    collaborations ||--o{ collaboration_edges : "collaboration_id"
    collaborations ||--o{ deliveries : "collaboration_id"
    sessions ||--o{ deliveries : "sender/recipient_session_id"
    tasks ||--o{ task_sessions : "task_id"
    sessions ||--o{ task_sessions : "session_id"
```

> 图中 `agents`、`session_subscriptions`、`session_events`、`session_inbox` 为新增；其余关系保持现有 Session 绑定。

### 6.2 `agents`（建议名：AgentProfile）

```text
agents
  id TEXT PK
  name TEXT NOT NULL
  role TEXT NOT NULL DEFAULT 'worker'
  description TEXT
  model_config_id TEXT REFERENCES model_configs(id)
  adapter_type TEXT NOT NULL DEFAULT 'pydantic_ai'
  system_prompt TEXT NOT NULL DEFAULT ''
  tool_policy_json TEXT NOT NULL DEFAULT '{}'   -- allow/deny 白名单
  permissions_json TEXT NOT NULL DEFAULT '{}'
  default_workspace TEXT
  memory_scope TEXT NOT NULL DEFAULT 'session'  -- session | agent
  enabled INTEGER NOT NULL DEFAULT 1
  archived INTEGER NOT NULL DEFAULT 0
  created_at TEXT NOT NULL
  updated_at TEXT NOT NULL
```

### 6.3 `sessions` 增量字段

```text
agent_id TEXT NULL REFERENCES agents(id) ON DELETE RESTRICT
agent_snapshot_json TEXT NOT NULL DEFAULT '{}'
session_overrides_json TEXT NOT NULL DEFAULT '{}'
```

保留现有 `model_config_id`、`model_snapshot_json`、`system_prompt`、`permissions_json`、`workspace_path`、`adapter_type` 作为**有效配置快照**，避免一次性删除旧字段造成兼容风险。

### 6.4 配置解析优先级

```text
effective_config =
    agent_snapshot（创建时冻结）
  + session_overrides（显式覆盖）
```

建议只允许以下 override 进入第一批：

- `workspace_path`（会话独立工作区）
- `system_prompt_append`（追加，不替换 Agent 角色）
- `permissions`（只能收紧，不能越权放宽）
- `model_config_id`（需 UI 明确提示“此会话偏离 Agent 默认模型”）

不建议第一批允许 Session 覆盖 `adapter_type` 和工具策略；这两项决定运行时边界，应由 Agent 配置层统一管理。

### 6.5 迁移策略

推荐 **每个旧 Session 生成一个 legacy Agent**：

```text
agents.id = "agent_legacy_" + session.id
agents.name = session.name + "（legacy）"
agents.<config> = session 当前字段
sessions.agent_id = 上述 id
sessions.agent_snapshot_json = 旧 Session 配置快照
```

优点：

- 旧数据零丢失，旧 Session 行为不变。
- 旧 Session 立即拥有可查看的 Agent 配置。
- 后续可以让用户把多个 legacy Agent 合并为一个，或“另存为 Agent”。

不推荐 migration 直接按名称/模型猜测合并；这会把“看起来同配置”误当成同一个 Agent。

---

## 7. 会话级长期事件订阅设计

### 7.1 为什么不改造 EventBus

`EventBus` 是进程内同步 fan-out，适合 UI 和审计；它不应该承担：

- 持久化、游标、replay；
- 订阅过滤；
- 收件箱和重试；
- 模型触发。

如果直接把 EventBus 改成持久化消息总线，会污染 UI 事件路径，也会让 `assistant_delta` 这类高频事件进入数据库。正确做法是：

```text
Runtime EventBus（进程内、同步、无状态）
        │
        ├── UI bridge / SignalHub / ExecutionEventRecorder（现有）
        │
        └── SessionEventLogWriter（新增，只持久化可订阅事件）
                    │
                    ▼
            session_events（追加日志，全局 seq）
                    │
                    ▼
            SubscriptionRuntime（匹配、过滤、授权、游标）
                    │
          ┌─────────┴─────────┐
          ▼                   ▼
   observe：只写 inbox     wake：写 inbox + 唤醒 SessionWorker
          │                   │
          ▼                   ▼
   UI/事件查看             SessionWorker 串行执行
```

这样“被动状态监听”和“主动模型执行触发”在结构上解耦：EventBus 永远不直接调用模型；只有 `SubscriptionRuntime` 的 `wake` 策略可以请求 worker。

### 7.2 新增表

#### `session_events`

```text
session_events
  seq INTEGER PRIMARY KEY AUTOINCREMENT
  event_id TEXT NOT NULL UNIQUE
  kind TEXT NOT NULL
  session_id TEXT NULL
  collaboration_id TEXT NULL
  turn_id TEXT NULL
  task_id TEXT NULL
  status TEXT NULL
  payload_json TEXT NOT NULL DEFAULT '{}'
  created_at TEXT NOT NULL
```

- 只记录可订阅/可展示的控制事件：`session_status`、`turn_started`、`turn_finished`、`delivery`、`collaboration`、`tool_call`、`tool_result`、`task`、`subscription_blocked`。
- 不记录 `assistant_delta` 和完整消息正文；正文仍由 `messages` 持有。
- `payload_json` 只存过滤/展示所需字段，单条上限建议 4KB；不存完整工具输出、文件内容、密钥、Authorization、完整提示词。
- `seq` 是全局单调游标；重启后按 `seq` 续读。
- 索引：`(session_id, seq)`、`(collaboration_id, seq)`、`(kind, seq)`。

#### `session_subscriptions`

```text
session_subscriptions
  id TEXT PRIMARY KEY
  subscriber_session_id TEXT NOT NULL REFERENCES sessions(id)
  collaboration_id TEXT NULL REFERENCES collaborations(id)
  source_session_ids_json TEXT NOT NULL DEFAULT '[]'
  event_kinds_json TEXT NOT NULL DEFAULT '[]'
  filter_json TEXT NOT NULL DEFAULT '{}'
  trigger_mode TEXT NOT NULL DEFAULT 'observe'  -- observe | wake
  enabled INTEGER NOT NULL DEFAULT 1
  cursor_seq INTEGER NOT NULL DEFAULT 0
  batch_window_ms INTEGER NOT NULL DEFAULT 1000
  max_events_per_wake INTEGER NOT NULL DEFAULT 20
  max_wakes_per_minute INTEGER NOT NULL DEFAULT 6
  cooldown_s INTEGER NOT NULL DEFAULT 10
  max_chain_depth INTEGER NOT NULL DEFAULT 8
  expires_at TEXT NULL
  created_at TEXT NOT NULL
  updated_at TEXT NOT NULL
```

#### `session_inbox`

```text
session_inbox
  id TEXT PRIMARY KEY
  subscription_id TEXT NOT NULL REFERENCES session_subscriptions(id)
  session_id TEXT NOT NULL REFERENCES sessions(id)
  event_seq INTEGER NOT NULL
  event_id TEXT NOT NULL
  kind TEXT NOT NULL
  payload_json TEXT NOT NULL DEFAULT '{}'
  status TEXT NOT NULL DEFAULT 'queued'  -- queued/claimed/consumed/observed/blocked/uncertain/failed
  attempt_count INTEGER NOT NULL DEFAULT 0
  created_at TEXT NOT NULL
  claimed_at TEXT NULL
  consumed_at TEXT NULL
  error TEXT NULL
  UNIQUE(subscription_id, event_seq)
```

- `session_inbox` 是**控制面收件箱**，不是 `deliveries` 的替代。
- 唯一键保证同一订阅同一事件只入队一次。
- `observe` 模式写 `observed`，不生成 turn；UI 可读。
- `wake` 模式写 `queued`，由 worker 领取。

### 7.3 过滤模型

只做白名单字段的精确匹配，不做通用表达式引擎，不允许正则/脚本：

```json
{
  "source_session_ids": ["sess_b"],
  "kinds": ["turn_finished", "delivery"],
  "statuses": ["completed", "failed"],
  "tool_names": ["run_command"],
  "task_ids": ["task_x"],
  "collaboration_ids": ["collab_y"]
}
```

规则：

- 空数组表示“不限”；多个字段之间是 AND，同一字段多个值是 OR。
- 默认 `ignore_self=true`，不订阅自己产生的 turn 事件。
- 只允许订阅同一 collaboration 内、且存在 `source_session_id -> subscriber_session_id` 有向边的来源；跨边/跨协作拒绝。
- `wake` 默认只允许 `turn_finished`、`delivery`、`task` 等低频事件；`tool_call/tool_result` 需要用户显式勾选，避免工具风暴。

### 7.4 订阅生命周期

1. 用户在拓扑边或会话订阅面板创建订阅：选择来源、事件类型、过滤条件、`observe/wake`、批窗口、冷却、链深上限。
2. 创建时校验：同一协作成员、存在有向边、来源不是自己、`wake` 不超出权限。
3. `SubscriptionRuntime` 从 `cursor_seq` 开始匹配 `session_events`。
4. 命中后写 `session_inbox`；`observe` 直接 `observed`，`wake` 进入 `queued`。
5. `wake` 在批窗口/冷却满足后调用 `SessionWorker.enqueue_subscription(inbox_id)`。
6. Worker 领取 inbox 后，在**同一个 SQLite 事务**中创建 turn 并把 inbox 标 `consumed`；事务失败则 inbox 保持 `queued`。避免“模型没跑但事件丢了”或“turn 已建但 inbox 未消费”。
7. 如果 worker 已关闭/会话归档/协作暂停，inbox 保持 `queued`，不丢；恢复后继续。
8. 如果进程在 turn 创建后崩溃：turn 走现有 `interrupted` 恢复；inbox 已随事务置 `consumed`，不自动重放模型；只有 observe 事件可以安全重扫。若 turn 尚未创建，inbox 保持 `queued`（或 `claimed` 超时回队），可安全重试。

### 7.5 断线恢复

- `RuntimeManager.start()` 顺序建议：
  1. 现有 `turns.mark_interrupted()`、工具/副作用恢复、`bus.recover_startup()`；
  2. `SessionEventLogWriter.start()`（先订阅 EventBus，避免启动窗口丢事件）；
  3. `SubscriptionRuntime.start()`（加载启用订阅，按 cursor 补扫）；
  4. `scan_pending()` 扩展为同时扫描 queued delivery 和 queued inbox；
  5. 启动 idle watchdog。
- `session_events` 保留期建议 30 天；清理时不得删除大于任何启用订阅 `cursor_seq` 的事件；可归档到冷表。
- `scan_pending()` 仍只读 SQLite，不调用模型；补偿丢失的 asyncio 唤醒。
- 事件日志写入应在 EventBus listener 内同步提交，保证“事件已 emit 即可被后续恢复看到”；高频事件已过滤，性能可接受。

### 7.6 消息队列语义

| 队列 | 内容 | 谁消费 | 是否触发模型 |
|---|---|---|---|
| `deliveries` | Agent 间消息正文 | `SessionWorker` | 是，一次投递一次 turn |
| `session_inbox` | 订阅控制事件 | `SessionWorker` / UI | 仅 `wake` 且策略允许时 |
| `SessionWorker._queue` | 内存唤醒令牌 | Worker 自己 | 仅作为唤醒信号 |

`deliveries` 与 `session_inbox` 不合并：前者有 `source_turn_id` 和 peer 消息语义，后者有 `event_seq` 和订阅游标语义；合并会让唯一键、重试和恢复语义互相污染。

### 7.7 安全循环控制

必须作为订阅 MVP 的一部分，不是后续优化：

| 控制 | 默认 | 行为 |
|---|---|---|
| `ignore_self` | true | 不因自己的事件唤醒自己 |
| `max_chain_depth` | 8 | 超过后 inbox 标 `blocked`，发 `subscription_blocked` |
| `max_wakes_per_minute` | 6 | 滑动窗口限流 |
| `cooldown_s` | 10 | 同一订阅两次 wake 的最小间隔 |
| `max_events_per_wake` | 20 | 一个 turn 最多聚合多少事件 |
| `max_auto_turns_per_task` | 20 | 单 Task 自动订阅 turn 上限 |
| 现有 `max_deliveries` | 20 | 继续约束 peer 投递总量 |
| 现有 Task 预算 | 由 Task 配置 | 订阅 turn 也必须过 `BudgetService` |

其他规则：

- 拓扑允许成环，但创建时 UI 必须提示“检测到循环”，并显示最大链深/预算。
- 循环事件必须携带 `root_turn_id` 和 `chain_depth`；超过链深直接阻断，不靠模型自觉。
- `task.stop_condition` 当前只是自由文本，Runtime 没有结构化求值；订阅场景必须依赖预算、链深、wake 配额和显式 `finish_collaboration`，不能把自由文本当安全阀。
- `subscription_blocked` 需要人工恢复，不能自动清零；恢复动作写审计事件。

---

## 8. 增量改造清单

> 原则：**不重写 Session Runtime；不新增独立进程；不替换 DurableMessageBus；不删除旧字段；不做通用表达式引擎。**

### 阶段 0：冻结边界与 ADR（0.5–1 人日）

- [ ] 新增 ADR：`docs/ADR-SESSION-CENTRIC.md`
  - 明确 Agent=配置模板，Session=运行实例/通信节点。
  - 明确通信拓扑永远绑定 `session_id`。
  - 明确 `deliveries` 与 `session_inbox` 的边界。
- [ ] 记录现有 75 passed 基线、Migration 5、P6–P9 未提交改动保护规则。
- [ ] 不改代码；只写设计决策和验收口径。

**退出条件**：本文与 ADR 经用户确认；确认“一个 Session 是否允许多个 active 协作”等关键语义。

### 阶段 1：AgentProfile 配置层（2–3 人日）

- [ ] `domain/entities.py` 新增 `AgentProfile` dataclass；`Session` 增加 `agent_id`、`agent_snapshot`、`session_overrides`。
- [ ] `storage/migrations.py` 新增 Migration 6：
  - `agents` 表；
  - `sessions.agent_id`、`agent_snapshot_json`、`session_overrides_json`；
  - 为每个旧 Session 回填 legacy Agent；
  - 索引 `sessions(agent_id)`。
- [ ] `storage/repositories.py` 新增 `AgentRepository`；`SessionRepository` 支持按 `agent_id` 查询。
- [ ] `application/service.py` 新增：
  - `create_agent(...)`
  - `update_agent(...)`
  - `list_agents()`
  - `create_session(agent_id=..., overrides=...)`
  - `list_sessions(agent_id=...)`
- [ ] `runtime/agent_builder.py` 改为消费 `ResolvedAgentConfig`（Agent snapshot + session overrides），不再直接散读 Session 字段。
- [ ] 保留旧 `create_session` 参数路径，内部生成一个临时 legacy Agent，确保旧调用不破。
- [ ] UI：
  - 侧栏主标题改为“会话 / Sessions”；
  - 新建流程改为“选择 Agent（或新建 Agent 配置）→ 创建会话”；
  - 新增 Agent 资源配置页；现有 `NewAgentDialog` 拆成 `NewSessionDialog` + `AgentEditorDialog`。
- [ ] 测试：
  - 同一 Agent 创建 2 个 Session，ID/历史/记忆/状态完全隔离；
  - Agent 修改不影响已创建 Session；
  - 旧 Session migration 后行为不变；
  - 删除有 Session 的 Agent 被拒绝。

**退出条件**：同一 Agent 多 Session 可创建、可列出、可独立运行；旧数据库升级通过。

### 阶段 2：事件日志与订阅核心（3–5 人日）

- [ ] `runtime/events.py`：`RuntimeEvent` 增加 `event_id`（默认生成，不改变现有 listener 签名）；`EventBus.emit` 透传。
- [ ] 新增 `runtime/session_events.py`：
  - `SessionEventLogWriter` 订阅 EventBus；
  - 事件白名单、payload 压缩/脱敏；
  - 写入 `session_events`，返回 `seq`；
  - 查询 API：`list_after(seq, filters, limit)`。
- [ ] Migration 7：`session_events`、`session_subscriptions`、`session_inbox` 及索引。
- [ ] 新增 `runtime/subscriptions.py`：
  - 创建/更新/停用订阅；
  - 边授权校验；
  - 过滤匹配；
  - 游标推进；
  - inbox 写入与去重；
  - 批窗口/冷却/限流/链深；
  - `observe` 与 `wake` 分流。
- [ ] `runtime/session_worker.py`：
  - `TurnRequest` 增加 `subscription_id`、`inbox_event_id`；
  - 新增 `enqueue_subscription(inbox_id)`；
  - `_run_loop` 支持 `trigger="subscription"`；
  - turn 创建成功后再标记 inbox `consumed`；
  - 失败/取消/崩溃按现有 turn 恢复语义处理。
- [ ] `runtime/manager.py`：
  - 启动顺序接入 `SessionEventLogWriter`、`SubscriptionRuntime`；
  - `scan_pending()` 扩展扫描 queued inbox；
  - 关闭顺序先停订阅再停 worker；
  - `snapshot`/`get_peer_status` 继续保留，不做模型轮询。
- [ ] `application/service.py`：订阅 CRUD、inbox 查询、手工暂停/恢复订阅。
- [ ] 测试：
  - observe 命中不产生 turn；
  - wake 命中只产生一个 turn；
  - 过滤不命中不产生 inbox；
  - 跨边/跨协作拒绝；
  - 重启后从 cursor 续读，重复事件不重复入队；
  - 链深/限流/冷却触发 blocked；
  - 崩溃后不自动重放模型 turn。

**退出条件**：不依赖 UI 即可通过集成测试证明“空闲监听不烧 token，匹配才唤醒，重启可恢复”。

### 阶段 3：拓扑图产品化（2–3 人日）

- [ ] 保留 `collaboration_members`/`collaboration_edges` 的 Session 绑定，不改通信表。
- [ ] `start_collaboration` 增加服务层校验/返回：
  - 多成员必须显式 edges；
  - 允许成环，但返回 `cycle_detected` 与建议链深；
  - 每条边写入 `forward_mode`（先支持 `full`/`summary`，Runtime 按边读取；不改变默认 `full`）。
- [ ] UI `ConnectDialog` 改为图编辑器：
  - 多选成员；
  - 边列表（source → target）；
  - 明确“广播=多出边”“循环=成环”；
  - 显示最大投递/链深/预算。
- [ ] 拓扑节点显示 `Session 名 + Agent 名`，节点 ID 仍是 Session；边仍是 Session→Session。
- [x] ~~暂不放开同一 Session 多个 active 协作~~ **（已否决：ADR §3.5 已列全部改造点：manager 守卫、`active_for_session` 调用点、signal_hub 1:1 映射、UI 状态归属）**。原计划如下，保留供对照：
  - `SignalHub.snapshot` 增加 `collaboration_id`；
  - `get_peer_status` 增加协作参数；
  - `TurnRequest` 已有 `collaboration_id`，但 worker 需要明确当前 turn 属于哪个协作；
  - UI 需要“当前协作”选择器，避免多个协作状态混在一起。

**退出条件**：从 UI 能创建 3 个以上 Session 的单向、双向、广播、循环图；底层投递和预算行为可验证。

### 阶段 4：运行集成与恢复加固（2–3 人日）

- [ ] `RuntimeManager.start()` 恢复顺序固化并测试。
- [ ] `session_inbox` 状态机补齐：queued/claimed/consumed/observed/blocked/uncertain/failed。
- [ ] `subscription_blocked` 事件、人工恢复动作、审计记录。
- [ ] `scan_pending()` 对 inbox 的超时补偿；避免重复唤醒。
- [ ] 订阅暂停/恢复与 Task/Collaboration 生命周期联动。
- [ ] 预算：订阅 turn 与 delivery turn 共用 `BudgetService`；超预算暂停订阅而非静默继续。
- [ ] 日志/诊断：每条订阅的 cursor、last_match_at、wake_count、blocked_reason。

**退出条件**：强杀/重启/断网/暂停恢复测试通过；不出现重复模型调用或事件丢失。

### 阶段 5：UI 信息架构重构（3–4 人日）

- [ ] 一级导航：**会话 / 拓扑 / 任务 / Agents / 资源**。
- [ ] 会话列表：按 Agent 分组，但每行是一个 Session；显示 Session 状态、Agent 名称、模型、工作区。
- [ ] 会话窗口：标题为 `Session 名 · Agent 名`；Agent 只作为配置来源，不显示为运行状态主体。
- [ ] 拓扑：节点=Session；Agent 作为副标题/徽章；检查器展示 Agent、模型、工作区、订阅、边。
- [ ] Agents 资源页：角色、系统提示词、默认模型、工具策略、默认权限、默认工作区、memory scope；提供“从此 Agent 新建会话”。
- [ ] 资源页保留 Provider/模型/账号；不把 Provider/模型混入会话主列表。
- [ ] 订阅面板：来源边、事件类型、过滤、observe/wake、冷却、链深、当前 cursor、最近事件、暂停/恢复。
- [ ] i18n：去掉把 Session 叫 Agent 的文案；保留英文 “Agent” 仅指配置层。

**退出条件**：新用户能在不理解内部表的情况下说出“Agent 是模板，会话是正在跑的实例”；旧会话仍可打开。

### 阶段 6：真实验收与提交（2–3 人日）

- [ ] `python -m compileall -q src tests`
- [ ] `pytest -q`，基线 75 + 新增测试全部通过
- [ ] 真实桌面验收（不用 mock 模型/不伪造流式）：
  - 同一 Agent 两个 Session 同时运行；
  - 两个 Session 建立单向关系；
  - 双向关系；
  - 三节点广播；
  - 显式循环+链深阻断；
  - observe 不产生模型调用；
  - wake 只产生一次受控 turn；
  - 重启后 cursor 续读；
  - 跨边订阅被拒绝；
  - 预算/限流阻断后可人工恢复。
- [ ] 更新 `PROGRESS.md`、`docs/ARCHITECTURE-V2.md`、`docs/SESSION-CENTRIC.md`
- [ ] 只提交本阶段文件，不 `git add -A`，不覆盖 P6–P9 未提交改动。

---

## 9. 验收清单（可执行）

### 9.1 数据与迁移

- [ ] Migration 5 数据库可升级到 6/7，旧 6 个 Session 全部保留。
- [ ] 每个旧 Session 有且仅有一个 legacy Agent；`agent_snapshot` 与旧字段一致。
- [ ] 回滚脚本/备份策略明确；迁移失败不半写。

### 9.2 Agent 复用

- [ ] `Agent A` 创建 `Session A1/A2`，两者 `id` 不同、`session-{id}` 记忆不同、turn/message 不串。
- [ ] 修改 `Agent A` 的模型/提示词，不改变 A1/A2 的已冻结快照；新建 A3 才使用新配置。
- [ ] 删除有 Session 的 Agent 返回明确错误；归档 Agent 不影响已有 Session 运行。

### 9.3 通信拓扑

- [ ] 所有边、成员、delivery 的数据库列都是 `session_id`；不存在 `agent_id` 通信列。
- [ ] 同一 Agent 的 A1/A2 可作为两个独立节点建立 A1→A2 边。
- [ ] 三节点 A→B、A→C 为广播；A→B→C→A 为循环；运行受 `max_deliveries`/链深约束。
- [ ] `forward_mode` 至少一条边可验证 `full` 与 `summary` 差异（若本阶段实现）。

### 9.4 订阅

- [ ] `observe` 命中：`session_inbox` 有记录，`turns` 数量不变，模型调用数为 0。
- [ ] `wake` 命中：只新增一个 turn；同一事件重复 emit 不重复入队。
- [ ] 过滤：不匹配的 kind/source/status 不产生 inbox。
- [ ] 授权：跨协作、无有向边、自己订阅自己均拒绝。
- [ ] 重启：停止应用后产生事件，重启按 cursor 补扫；已消费事件不重复触发。
- [ ] 崩溃：turn 已创建但未完成，重启后 turn=`interrupted`，inbox 不自动重放模型。
- [ ] 循环：超过 `max_chain_depth` 或 `max_wakes_per_minute` 后 `blocked`，无新增模型调用。
- [ ] 预算：订阅 turn 超预算后暂停，事件保留，人工恢复后继续。

### 9.5 UI

- [ ] 左侧主列表标题是“会话”，每行是 Session；Agent 名称作为副标题/分组。
- [ ] “新建 Agent”不再直接创建 Session；创建会话时必须选择/新建 Agent 配置。
- [ ] 拓扑节点可区分“同一个 Agent 的两个 Session”。
- [ ] Agent 资源页可编辑角色/模型/工具策略/默认权限/工作区。
- [ ] 订阅面板能看见 cursor、最近事件、暂停/恢复和 blocked 原因。

---

## 10. 需要你确认的决策

> 下面 6 项会直接决定 Migration 6/7 和 UI 范围；未确认前不进入实现。

1. **Agent 配置粒度**
   建议：Agent 管角色、system prompt、默认模型、adapter、工具 allow/deny、默认权限、默认工作区、memory scope；Session 只允许工作区、追加提示词、权限收紧、显式模型覆盖。
   需要确认：是否允许 Session 覆盖模型？是否允许 Session 放宽权限？（建议不允许放宽）

2. **同一 Session 是否允许同时参加多个 active 协作**
   建议：第一阶段不允许；一个 Session 同时最多一个 running/paused 协作，但在该协作内支持任意有向图（单向/双向/广播/循环）。后续如需要多协作，再引入 `collaboration_id` 上下文和 UI 选择器。
   需要确认：是否接受这个边界，还是本轮就要多协作并行？

3. **`wake` 的默认权限**
   建议：默认 `observe`；`wake` 必须显式开启，且只对 `turn_finished`、`delivery`、`task` 等低频事件开放。`tool_call/tool_result` 要单独勾选。
   需要确认：是否允许订阅直接自动跑模型，还是所有 wake 都要用户确认一次？

4. **Agent 级记忆**
   建议：默认仍用 `session-{session_id}`；`memory_scope=agent` 只作为显式选项，不默认共享，避免同一 Agent 多会话上下文串味。
   需要确认：是否需要 Agent 共享记忆？

5. **旧 Session 迁移**
   建议：每个旧 Session 生成一个 legacy Agent，保留原行为；不自动按名称/模型合并。
   需要确认：是否接受旧会话显示为“legacy Agent”，后续再手工合并/另存？

6. **UI 命名**
   建议：主界面用“会话 / Sessions”，配置层用“Agents / Agent 配置”；彻底停止把 Session 叫 Agent。
   需要确认：是否保留现有“Agent”作为会话的别名，还是彻底改文案？

---

## 11. 明确不做

- 不重写 `SessionWorker` 的串行执行内核，不改成每 Agent 一个 worker。
- 不新建独立 Runtime 进程、不做 WebSocket/A2A/MCP 传输层。
- 不把 `EventBus` 改造成通用消息总线。
- 不把 `deliveries` 和 `session_inbox` 合并。
- 不做通用过滤表达式/脚本/正则引擎。
- 不允许模型轮询、不允许模型自行决定订阅。
- 不自动重放崩溃时已开始的模型 turn。
- ~~不在第一阶段放开同一 Session 多 active 协作。~~ **（已否决：ADR 要求支持多协作并行；改造点见 ADR §3.5。）**
- 不删除 `sessions` 旧配置列，不做破坏性重命名。
- 不覆盖/回滚 P6–P9 未提交改动，不执行 `git add -A`。

---

## 12. 文件影响地图（预估）

| 文件 | 改动 |
|---|---|
| `domain/entities.py` | 新增 `AgentProfile`；`Session` 增加 agent 字段 |
| `storage/migrations.py` | Migration 6/7；agents、session_events、subscriptions、inbox；legacy 回填 |
| `storage/repositories.py` | `AgentRepository`、订阅/事件/收件箱仓储 |
| `application/service.py` | Agent CRUD、从 Agent 创建 Session、订阅 CRUD、inbox 查询 |
| `runtime/agent_builder.py` | 消费 `ResolvedAgentConfig` |
| `runtime/events.py` | `RuntimeEvent.event_id`；不改变 fan-out 语义 |
| `runtime/execution_recorder.py` | 保持审计职责；不承担订阅游标 |
| `runtime/session_events.py`（新） | 事件日志 writer/reader |
| `runtime/subscriptions.py`（新） | 过滤、授权、游标、inbox、wake 策略 |
| `runtime/session_worker.py` | 订阅 trigger + inbox 消费 + 恢复语义 |
| `runtime/manager.py` | 启动/关闭顺序、scan_pending、订阅运行时 |
| `ui/main_window_v2.py` | 会话主列表、按 Agent 分组、新建流程 |
| `ui/dialogs_v2.py` | `NewSessionDialog`、`AgentEditorDialog`、订阅配置 |
| `ui/topology_v2.py` | Session 节点 + Agent 徽章；多成员/边图编辑器 |
| `ui/pages_v2.py` | Agents 资源页、订阅面板 |
| `ui/components.py` / `i18n.py` | 文案、状态、订阅组件 |
| `tests/` | Agent 复用、订阅过滤/恢复、循环保护、拓扑图 |

---

## 13. 版本与风险

- 迁移风险：Migration 6/7 必须先在数据库副本上演练；旧 Session 回填失败要整体回滚。
- 兼容风险：`Session` dataclass 新字段必须有默认值；旧调用 `create_session` 不能破。
- 运行风险：事件日志写同步 SQLite 可能增加 turn 延迟；通过白名单过滤和批量写入控制。
- 产品风险：如果 UI 继续把 Session 叫 Agent，底层改完用户仍然感知不到；阶段 5 必须做文案和导航重构。
- 范围风险（保留）：同一 Session 多 active 协作会牵动 SignalHub、`get_peer_status`、worker 当前协作上下文和 UI 状态归属；**该风险已由 ADR §3.5 显式承担**，阶段 3 必须逐项改造，不得只删 `active_for_session()` 查询。
