# ADR-001：Session-Centric Runtime、订阅与多协作

- 状态：**Accepted（用户已批准，进入增量实施）**
- 日期：2026-11-30
- 取代：`docs/SESSION-CENTRIC-AUDIT.md` 第 10 节中“第一阶段只允许一个 active 协作”的建议
- 约束：保留现有 Runtime、SessionWorker、EventBus、Delivery 和 Session 通信表；不重新设计内部通信协议；不新增独立进程。
- 配套：数据模型、合并规则、Migration 8 DDL、备份/回滚、验收映射见 `docs/DATA-MODEL-SESSION-CENTRIC.md`；本文只定决策与边界。

## 1. 决策

1. **AgentProfile 是配置层。** Agent 只承载角色、system prompt、默认模型、adapter、工具策略、默认权限、默认工作区、memory scope；Agent 不运行、不排队、不持有 turn/status。
2. **Session 是运行与通信主体。** Session 才拥有 `SessionWorker`、上下文、turn、订阅、协作边和状态。
3. **Session 创建时冻结 Agent 快照。** Agent 后续修改默认不回溯已有 Session；Session 可以显式覆盖模型、提示词和工具配置；权限默认只能收紧，任何权限提升必须独立授权。
4. **同一 Session 可以并行参与多个协作。** 通信关系并行，但同一 Session 的 Turn 仍由统一 `SessionWorker` 串行队列执行。
5. **默认 Observe，Wake 必须显式授权。** 监听与模型执行解耦；等待期间不得调用模型。授权是**订阅级长期凭据**（`subscription_wake_grants`），不是每次唤醒弹窗确认；无凭据的 `wake` 订阅运行时降级为 `observe`。
6. **记忆默认会话隔离。** Agent、Workspace、Collaboration 级共享记忆必须显式开启。`memory_scope ∈ {session, collaboration, agent, workspace}`，广度 `workspace > agent > collaboration > session`，Session 只能变窄，不能自行放宽（见 `docs/DATA-MODEL-SESSION-CENTRIC.md` §7）。
7. **旧 Session 迁移为独立 Legacy Agent。** 不自动合并，不破坏旧会话、消息、任务、协作和投递。
8. **UI 彻底会话中心。** 主入口是新建会话；Agent 只作为配置资源；Provider/模型/账号在资源层。
9. **拓扑是通用有向图。** 单向、双向、广播、汇聚、循环、网状都是同一图结构上的路由结果，不为每种模式单独实现通信引擎。

## 2. 目标模型

```text
Provider / Model / Account
        │
        ▼
   AgentProfile（可复用）
        │ snapshot at session creation
        ▼
     Session（运行实例）
        ├── SessionWorker（串行 Turn）
        ├── SessionSubscription（长期监听）
        ├── SessionInbox（持久收件箱）
        └── CollaborationEdge（Session↔Session 有向图）
```

### 2.1 配置解析

```text
effective_session_config =
    agent_snapshot（创建时冻结）
  + session_overrides（显式覆盖）
```

- Agent 配置修改不自动影响已有 Session。
- Session override 第一批允许：模型、追加提示词、工具策略、工作区、权限收紧、memory scope。**`adapter_type` 不可被 Session 覆盖**（改适配器 = 新建 Session），`system_prompt` 只能追加不能替换/删除，`tool_policy` False 胜，`permissions` 逐键取交，`memory_scope` 只能变窄。
- 权限提升必须走独立授权入口：`permission_grants` 行是唯一有效凭据，`allow_permission_elevation=True` 只是"允许发起授权"的开关，不构成授权证据；默认 UI 不提供"放宽权限"的快捷开关。
- 合并优先级与逐项规则的完整表见 `docs/DATA-MODEL-SESSION-CENTRIC.md` §4、§5。

### 2.2 状态三轴

`Session.status` 继续保留为执行状态的兼容投影，但产品层拆成三个独立维度：

| 维度 | 状态 |
|---|---|
| 执行状态 | `idle / queued / running / paused / failed` |
| 连接状态 | `unknown / connecting / reconnecting / connected / disconnected / auth_expired / auth_missing` |
| 订阅状态 | `watching / paused / blocked / not_subscribed` |

- 执行 `idle` 不等于订阅停止。
- 关闭会话窗口不停止 SessionWorker，也不停止订阅。
- 订阅状态由 `session_subscriptions` 聚合，不能复用 `sessions.status` 表达。
- 连接状态落 `sessions.connection_status / connection_detail / last_connected_at`（Migration 8），只有 Adapter 真实探测结果可写 `connected`；本地 API 适配器未探测前保持 `unknown`。

## 3. 多协作语义

### 3.1 允许

- 一个 Session 可同时作为多个 `collaborations` 的成员。
- 一个 Session 可同时监听多个来源 Session，只要每个来源都在对应协作内存在指向它的有向边。
- 同一 Agent 的多个 Session 可互相通信。
- 协作关系可以在不同 Task 下并行，但每次投递必须携带 `collaboration_id` 和 `task_id`。

### 3.2 Turn 上下文

`TurnRequest` 必须携带 `collaboration_id`；一个 Turn 只属于一个协作上下文：

- 用户手动发送：`collaboration_id=None`，不暴露协作工具。
- Delivery 触发：来自 `deliveries.collaboration_id`。
- Subscription 触发：来自 `session_subscriptions.collaboration_id`；若订阅跨多个协作，必须拆成多个订阅，不把多个协作混进一个 Turn。
- `SessionWorker` 仍按 Session 串行执行；不同协作的待执行事件进入同一队列，由队列决定顺序。

### 3.3 任务与预算归属

- `Task` 是协作/Turn 的预算与恢复边界；`collaboration.task_id` 和 `turn.task_id` 继续作为归属。
- 同一 Session 参与多个 Task 时，每个 Turn 只能有一个 `task_id`；不能把一个 Turn 的消耗同时记到多个 Task。
- 用户手动 Turn 不属于协作 Task；订阅 Turn 必须归属订阅绑定的 Task（若订阅未绑定 Task，则创建一个订阅 Task 或拒绝 wake）。
- 预算检查在 Turn 创建前和 Turn 内继续走 `TaskBudgetService`；订阅不得绕过。
- 多协作的投递去重仍由 `(collaboration_id, source_turn_id, recipient_session_id)` 保证；同一内容通过多个协作到达，按协作分别计费，不跨协作误去重。

### 3.4 循环控制

- 通用图允许成环；创建时返回 `cycle_detected` 和最大链深建议，但不阻止用户显式创建。
- 运行期必须检查 `root_turn_id`、`chain_depth`、`max_chain_depth`、`max_deliveries`、`max_wakes_per_minute`、`cooldown_s` 和 Task 预算。
- 超过阈值时阻断并写 `subscription_blocked` / `collaboration` 审计事件，不调用模型。
- `stop_condition` 仍是自由文本提示，不作为安全阀；安全阀是预算、链深、投递上限和显式结束。

### 3.5 解除单协作限制的真实改造点（不是删一个查询）

单协作不是一条 SQL 的口味问题，现有代码有四处硬绑定，必须一起改：

| 位置 | 现状 | 改造后 |
|---|---|---|
| `src/agent_workbench/runtime/manager.py:374-376` | `active_for_session()` 命中即 `raise ValueError("已有进行中的协作")` | 删除创建守卫；改为"允许加入多个协作"，仅在成员/边重复时拒绝 |
| `src/agent_workbench/storage/repositories.py:765` | `active_for_session()` 返回单个 `Collaboration` | 新增 `active_for_session_list()` 返回列表；旧方法保留为兼容（取最近一条），调用点逐个迁移 |
| `src/agent_workbench/runtime/manager.py:96`、`runtime/signal_hub.py:257` | 用单值判断"是否在协作中/是否打开信号" | 改为按 `collaboration_id` 分别判断；`ensure_worker` 与 `notify` 不再依赖单一协作 |
| `src/agent_workbench/runtime/signal_hub.py:250` | `self._by_session` 是 session→collaboration 的 1:1 内存映射 | 改为 `session_id → {collaboration_id: state}` 多值映射；`get_peer_status` 必须带 `collaboration_id` 或返回该会话全部协作的分组结果 |

验收方式：同一 Session 同时加入两个协作后，两个协作的投递都能到达且各自可查；`get_peer_status` 不出现"后加入的协作覆盖先前协作"的静默丢失。UI 状态归属按 `collaboration_id` 分组展示，不使用单一"当前协作"字段。

## 4. 事件持久化可靠性

### 4.1 写前日志边界

不能只在 EventBus 上挂一个异步 DB listener。关键控制事件必须在**派发给 UI/订阅之前**持久化：

```text
state change commit
      ↓
EventJournal.append(event)  ← 同步 SQLite，分配全局 seq
      ↓
EventBus.dispatch(event with seq)
```

- `EventBus.emit` 若配置了 journal，先同步 append，再 fan-out。
- `assistant_delta` 等高频事件不进入 journal。
- 关键事件白名单：`session_status`、`turn_started`、`turn_finished`、`delivery`、`collaboration`、`tool_call`、`tool_result`、`task`、`subscription_blocked`。
- 崩溃窗口：若状态已提交但进程在 emit 前崩溃，启动恢复会从 `turns`、`deliveries`、`collaborations` 重建缺失状态，并标记 interrupted/uncertain；若 journal 已写但 UI 未收到，重启后从 `seq` 补读。事件日志不是唯一事实来源，数据库状态仍是事实来源。
- journal 写入失败必须回滚事务、不派发、Turn 记 `failed_persist`，禁止"先发后补"。
- 不确定是否已执行的 Turn 进入人工核验队列 `turn_verifications`（`pending → confirmed_done / confirmed_not_done / abandoned`），`pending` 期间不自动重放、不自动投递同链后续事件；核验入口在会话详情页，不在启动时静默处理。

### 4.2 游标与收件箱事务

`SubscriptionRuntime` 对每个订阅处理事件时，在一个 SQLite 事务中完成：

1. `INSERT OR IGNORE session_inbox(subscription_id, event_seq, ...)`；
2. `UPDATE session_subscriptions SET cursor_seq = MAX(cursor_seq, event_seq)`。

匹配成功与游标推进同事务；不匹配事件也单独推进 cursor，避免无限重扫。`session_inbox` 唯一键 `(subscription_id, event_seq)` 保证跨重启不重复入队。

读取水位：每轮扫描先取 `watermark = MAX(seq)`，只处理 `seq <= watermark`，避免读到"seq 已分配但事务未提交"的空洞（`AUTOINCREMENT` 回滚会留洞）。单轮上限 500 条，处理完立即提交；崩溃整体回滚后从同一 cursor 重扫，靠唯一键幂等。

### 4.3 去重与因果链

- 事件：`event_id` 全局唯一；`seq` 全局单调。
- 投递：`(collaboration_id, source_turn_id, recipient_session_id)` 唯一。
- 订阅：`(subscription_id, event_seq)` 唯一。
- 唤醒：`session_wake_ledger(session_id, wake_key)`，`wake_key = source_turn_id + ':' + kind`；同一事件经多个协作/订阅到达时只唤醒一次，被抑制的仍写 inbox（`status='suppressed'`）供审计。
- 因果链：`trace_id` / `correlation_id` / `causation_id` / `root_turn_id` / `chain_depth` **落实际列**，不依赖不存在的 "Turn metadata"：`session_events` 与 `turns` 各加五列（Migration 8，见数据模型文档 §10.1/§10.2）；`deliveries` 继续用已有 `causation_id`。传播规则：`turn.causation_id = 触发事件 event_id`，`turn.root_turn_id` 沿链回溯到首个用户 Turn，`chain_depth = 触发事件.chain_depth + 1`。
- 同一事件通过多个协作到达不同订阅时，按订阅分别入箱；唤醒层去重，计费仍按各自 `collaboration_id`/`task_id` 归属，不跨协作误去重。
- 同一 Session 的事件顺序按 `session_events.seq` 升序；`SessionWorker` 串行队列保证执行顺序。

### 4.4 背压

- 每个订阅 `max_inbox_pending`（建议 500）；超过后 `status='blocked'`、`status_reason='inbox_overflow'`，停止入队并写 `subscription_blocked`，不丢旧事件。
- `max_events_per_wake` 限制单次 Turn 注入的事件数；多余事件留在 inbox。
- 优先级：`session_subscriptions.priority`（大者优先）；同一 Session 的待执行批次按 `(priority DESC, created_at ASC, seq ASC)` 排序，同一 `batch_window_ms` 内的同类事件合并为一次唤醒。
- 事件日志按 30 天保留；清理不得删除大于任何启用订阅 cursor 的 seq。
- `assistant_delta`、完整工具输出、完整消息正文不进入事件日志。

### 4.5 历史补读

订阅创建时支持：

- `from_now`：cursor = 当前最大 seq；
- `from_seq`：指定 cursor；
- `from_time`：按 `created_at` 找最近 seq；
- 默认 `from_now`，历史补读需要显式选择并受 `max_events` 限制（默认 200，上限 2000；回放只入 inbox，不直接唤醒）。
- 落库字段见数据模型文档 §10.3（`backfill_mode/backfill_from_seq/backfill_from_time/backfill_limit`）。

### 4.6 上下文注入控制

- 订阅事件默认只进入 `session_inbox` 和 UI，不自动全部注入模型上下文。
- `wake` Turn 只注入：
  - 事件类型、来源 Session、时间、状态、错误摘要；
  - 匹配的过滤字段；
  - 由服务端生成的简短事件摘要；
  - 不注入完整消息正文、工具 stdout、文件内容、密钥。
- 模型需要细节时通过工具读取，而不是把整个事件历史塞进 prompt。

### 4.7 生命周期

- 会话归档：订阅自动暂停（`paused`），inbox 保留；解除归档后可恢复。
- 会话删除：订阅、inbox 级联删除；先停止 worker，再删数据。
- 程序退出：停止订阅调度，保留 cursor/inbox；重启后 `RuntimeManager.start()` 在订阅调度启动后按启用订阅逐条 `backfill`，追平进程停机期间的 journal 事件。
- 协作结束：该协作下的订阅暂停或删除由用户选择；默认暂停，保留审计。

### 4.8 外部会话监听

- API/Codex/Web Adapter 只有真实支持事件推送或可验证轮询时才暴露 `connection_status`。
- 不伪造“已连接”；Web 页面 DOM 观察失败就是 `disconnected/auth_expired`，不自动宣称监听中。
- 外部轮询必须有最小间隔和预算，不得变成模型轮询。

## 5. 迁移顺序

**前提事实：Migration 6/7 已在工作树中存在（未提交，属 P6–P9 改动），不是待写代码。** 阶段 1/2 的工作是核对既有 DDL 语义、补齐边界，不是重新建表。

- Migration 6（既有）：`agents`、`sessions.agent_id/agent_snapshot_json/session_overrides_json/tool_policy_json/memory_scope`、Legacy Agent 回填。验收口径见 `docs/DATA-MODEL-SESSION-CENTRIC.md` §3。
- Migration 7（既有）：`session_events`、`session_subscriptions`、`session_inbox`、`turns.subscription_id/inbox_event_id`。
- Migration 8（新增）：因果链列（`session_events`/`turns` 各五列）、订阅 `status/status_reason/backfill_*`、`subscription_wake_grants`、`permission_grants`、`sessions.connection_*`、`turn_verifications`、`session_wake_ledger`；完整 DDL 与 down 脚本见数据模型文档 §10。
- 迁移前备份真实数据库到 `%LOCALAPPDATA%\AgentWorkbench\backups\workbench_pre_migration<N>_<UTC>.db`，`integrity_check` 必须 `ok`；在副本上演练并通过行数/快照一致性断言后才动真实库；失败用备份覆盖回滚，禁止手工打补丁。
- 旧 Session 不删除、不改 ID、不改历史；只增加 agent 关联和快照。

## 6. 验收门禁

- 同一 Agent 创建两个 Session，历史/记忆/worker/拓扑节点隔离。
- 同一 Session 同时参与两个 active 协作，接收两个来源的 Delivery 和 Subscription，不串上下文。
- 一个 Session 监听多个来源，observe 不产生 Turn，wake 只产生受控 Turn。
- 单向、双向、广播、汇聚、循环、网状均由同一有向图运行；循环受链深/预算阻断。
- 程序重启后 cursor 续读、inbox 去重、queued 事件继续；不确定 Turn 不自动重放。
- 真实桌面验证，不使用 Mock 冒充端到端；单元测试可 Mock 外部模型。
- 保持现有 75 passed 基线；新增测试必须覆盖迁移、订阅、恢复、多协作。

## 7. 实施状态（2026-11-30，R6）

- R0–R6 已完成并由独立监督 Agent 逐批复核；R1 的快照偏差（新快照包含 R1 改动）按裁决 A 记录并接受；R6 首轮因 B1/B2/C1 收尾缺陷不通过，修复后复验通过。
- 代码落点：`runtime/subscriptions.py`（按批唤醒、冷却/限流、回填）、`runtime/events.py`（关键事件先持久化）、`storage/subscriptions.py`（claim/ledger/收件箱）、`runtime/manager.py`（启动追平）、`ui/*_v2.py`（会话中心）、`application/service.py`（AgentProfile、订阅、Legacy、核验）。
- 真实验收：Codex 单轮；同 AgentProfile 三会话、双 active 协作、双订阅、空闲零调用、自动唤醒、多轮；两个独立进程重启续读；R6 补 600 秒空闲 Observe 与运行中强杀恢复（Turn→interrupted、pending 核验、无自动重放）。证据见 `artifacts/acceptance/session_centric/R5_E2E.md`、`R6_FINAL.md`。
- 自动化：`pytest -q` 109 passed（R6 final 49.61s），`compileall` 通过。
- 已知边界：外部适配器断线仅依赖 Adapter 上报，未做网络故障注入；UI 复杂交互以 offscreen 冒烟为主；拓扑未升级为每协作独立图层；`idx_inbox_collab_event` 未纳入 Migration 8。
