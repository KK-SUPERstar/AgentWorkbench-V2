# Session-Centric 数据模型与可靠性设计

- 状态：**Accepted（阶段 0 交付物，配套 `docs/ADR-SESSION-CENTRIC.md`）**
- 日期：2026-11-30
- 事实基线：工作树（HEAD `625c91e` + P6–P9 与 Session-Centric 未提交改动）。**Migration 8 已落地并通过 93 项测试（含真实库 v7 副本演练）**；本文件以工作树 DDL 为准。
- 约束：只做增量；不改已有表主键、不删旧列、不改历史行 ID；SQLite 单库单进程写。

> 阅读顺序：先看第 1 节"文档与代码的差异"，再看各节规则。第 10 节是唯一允许新增的 DDL（Migration 8）。

---

## 1. 文档与代码的现状差异（必须先对齐）

| 能力 | 工作树实际状态 | 本文件结论 |
|---|---|---|
| `agents` 表 + Legacy 回填 | 已在 Migration 6 落地（`storage/migrations.py` 版本 6） | 保留，补规则（§3） |
| `sessions.agent_id/agent_snapshot_json/session_overrides_json/tool_policy_json/memory_scope` | 已加列 | 保留 |
| `session_events` / `session_subscriptions` / `session_inbox` | 已在 Migration 7 落地 | 保留，补列（§10） |
| `turns.subscription_id` / `inbox_event_id` | 已加列 | 保留 |
| 订阅运行时 | `runtime/subscriptions.py`、`storage/subscriptions.py`、`storage/event_log.py` 已存在（未提交） | 阶段 2 是"加固 + 补列"，不是从零实现 |
| 因果链字段 | 已在 Migration 8 落地：`session_events`/`turns` 的 trace/correlation/causation/root/chain 列；`deliveries` 补 chain/trace/correlation | 已实现（§10.1、§10.2） |
| 订阅状态机 | 已在 Migration 8 落地 `status/status_reason`，`enabled` 作为兼容投影同事务维护 | 已实现（§10.3） |
| wake 授权凭据 | 已在 Migration 8 落地 `subscription_wake_grants`；`AppService.create_subscription` 的 Wake 必须显式 `wake_authorized=True` 并写入 grant | 已实现（§10.4） |
| 权限提升审计 | 已在 Migration 8 落地 `permission_grants`；创建会话时显式放宽权限会写授权行 | 已实现（§10.5） |
| 连接状态 | 已在 Migration 8 落地 `sessions.connection_status/connection_detail/last_connected_at` | 已实现（§10.6） |
| 不确定 Turn 人工核验 | 已在 Migration 8 建 `turn_verifications` 表；启动中断后写 pending，人工确认为后续 UI 阶段 | 表已落地，处置 UI 待补（§10.7） |
| 跨订阅唤醒去重 | 已落地 `session_wake_ledger` 与 `InboxRepository.claim_pending` 批次消费；同一事件跨订阅只进入一个串行 Turn | 已实现（§10.8） |
| 历史补读起点 | 已落地 `backfill_*`；`SubscriptionRuntime.backfill` 支持从显式 cursor/时间点补读 | 已实现（§10.3） |

**结论：ADR §5 描述的 "Migration 6/7" 已经是既有代码，真正待做的是 Migration 8 的补列与 §4–§9 的规则落地。阶段 1 的任务不是"建表"，而是"验证既有表的语义、补 Legacy 边界、把权限收紧变成可验证规则"。**

---

## 2. 实体关系

```text
model_configs ──1:N── agents ──1:N(snapshot)── sessions
                                                   ├─ turns ── messages / tool_calls
                                                   ├─ session_subscriptions ── session_inbox
                                                   ├─ collaboration_members ── collaborations ── collaboration_edges
                                                   └─ session_events（全局 seq，按 session_id 归属）
```

- `agents` 不参与运行：没有 status、没有队列、没有 turn。
- `sessions` 是唯一运行主体；`SessionWorker` 只按 `session_id` 建。
- 通信全部按 `session_id`，Agent 不进入任何通信表。

---

## 3. AgentProfile 与 Legacy 回填

### 3.1 字段语义（对齐 Migration 6，不再新增列）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `id` | TEXT | PK | `agent_<rand>`；Legacy 固定 `agent_legacy_<session_id>` |
| `name` | TEXT | NOT NULL | 展示名；Legacy 为 `<原会话名>（legacy）` |
| `role` | TEXT | NOT NULL DEFAULT `worker` | 角色标签，仅用于提示与筛选，不参与权限 |
| `description` | TEXT | DEFAULT `''` | 说明 |
| `model_config_id` | TEXT | NOT NULL, FK → `model_configs` RESTRICT | 默认模型 |
| `adapter_type` | TEXT | NOT NULL DEFAULT `pydantic_ai` | `pydantic_ai` / `codex` / `web_playwright`；**Session 不可覆盖** |
| `system_prompt` | TEXT | DEFAULT `''` | 基础提示词 |
| `tool_policy_json` | TEXT | DEFAULT `'{}'` | 工具默认开关 |
| `permissions_json` | TEXT | DEFAULT `{"read":true,"write":false,"terminal":false,"dangerous":false}` | 默认权限上限 |
| `default_workspace` | TEXT | 可空 | 默认工作区 |
| `memory_scope` | TEXT | DEFAULT `session` | 默认记忆范围（§7） |
| `enabled` | INTEGER | DEFAULT 1 | 停用后不能新建 Session，不影响已有 Session |
| `archived` | INTEGER | DEFAULT 0 | 归档后不出现在资源列表；已有 Session 不受影响 |

### 3.2 回填规则（已由 Migration 6 执行，此处固化验收口径）

1. 每个旧 Session 生成**且仅生成**一个 Legacy Agent，ID 规则 `agent_legacy_<session_id>`，`INSERT OR IGNORE` 幂等。
2. 快照来源：`model_config_id`、`adapter_type`、`system_prompt`、`permissions_json`、`workspace_path → default_workspace`，`tool_policy={}`、`memory_scope='session'`。
3. **不做名称/提示词合并**：提示词相同不代表用户意图相同，禁止聚类。
4. 回填后 `sessions.agent_id` 必须全部非空；`agent_snapshot_json` 必须与 agents 行一致（验收 SQL：两表 JOIN 后快照字段逐项相等，0 行差异）。
5. Legacy Agent 可以改名、改默认配置，但**不回溯**已有 Session（快照已冻结）；Legacy Agent 因 `ON DELETE RESTRICT` 不可删除，除非其全部 Session 已删除。
6. 旧 Session 的 ID、消息、turn、task、协作边、投递全部不动；回填只写 `agent_id` 与 `agent_snapshot_json`。

---

## 4. 有效配置解析（effective session config）

`effective = frozen_snapshot ⊕ session_overrides`，逐项规则：

| 维度 | 规则 | 冲突时 | 代码位置 |
|---|---|---|---|
| `adapter_type` | 只取 Agent 值，Session 无此入口 | 不允许覆盖 | `application/service.py:340` |
| `model_config_id` | override 优先 | override 胜 | `service.py:389-390` |
| `system_prompt` | `snapshot.system_prompt + "\n\n" + override.system_prompt_append` | 只能追加，不能删除或替换 | `service.py:406-409` |
| `tool_policy` | `snapshot ∪ override`，**False 胜**（禁用不可被 Session 重新打开，除非该工具对应权限在有效权限中为真） | 收紧胜 | `service.py:398-401` |
| `permissions` | 逐键 `snapshot[key] AND override[key]` | 收紧胜；放宽必须授权（§5） | `service.py:372-382` |
| `workspace` | override 优先，必须解析为绝对路径且落在允许根内 | override 胜 | `service.py:365-367` |
| `memory_scope` | 只允许**变窄**（§7.2），默认 `session` | 窄者胜 | `service.py:402-404` |

- 快照在 `create_session` 时写入，之后 Agent 修改默认配置**不影响**已有 Session；如需生效，用户显式在 Session 上 override。
- `session_overrides_json` 只记录用户显式改动，不存派生值；派生值落在 `sessions` 的投影列（`tool_policy_json`、`memory_scope`、`permissions_json`）便于查询与 UI 展示。

---

## 5. 权限模型与提升授权

### 5.1 维度与判定

维度固定四个：`read`、`write`、`terminal`、`dangerous`。

```text
effective[key] = bool(snapshot.permissions[key]) AND bool(override.get(key, snapshot.permissions[key]))
```

- 默认 `read=true`，其余 false。
- 任一 `write` 或 `terminal` 为真时，`workspace_path` 必须非空（`service.py:383-384`、`472-473`）。
- `dangerous` 为真时必须同时有 `workspace_path` 与 `terminal`，否则拒绝。

### 5.2 提升授权（独立入口）

- `create_session(..., allow_permission_elevation=True)` 只是"允许进入授权流程"的开关，**不构成授权凭据**。
- 真正的授权是 `permission_grants` 行（§10.5）：`(session_id, permission)` 唯一，记录 `granted_by`、`reason`、`granted_at`、`expires_at`、`revoked_at`。
- 校验顺序：先算 effective；若某键为 true 而 snapshot 为 false，则必须存在未过期、未撤销的 grant，否则 `raise ValueError("权限提升需要独立授权")`。
- 每次提升写一条 `execution_events(kind='permission_grant')` 审计；UI 不提供"一键放宽"，只提供"申请授权"对话框（阶段 5）。
- 收紧无需授权；降权立即写回 `sessions.permissions_json` 并使对应 grant 失效（`revoked_at`）。

---

## 6. 状态三轴

| 轴 | 存储 | 取值 | 写入方 | 说明 |
|---|---|---|---|---|
| 执行状态 | `sessions.status` | `idle/queued/running/paused/failed` | `SessionWorker` | 兼容旧 UI 的投影，不由订阅改写 |
| 连接状态 | `sessions.connection_status` + `connection_detail` + `last_connected_at` | `unknown/connecting/reconnecting/connected/disconnected/auth_expired/auth_missing` | Adapter | API/Codex/Web 各自真实上报；无信号保持 `unknown` |
| 订阅状态 | 由 `session_subscriptions` 聚合 | `not_subscribed/watching/paused/blocked` | `SubscriptionRuntime` | 不落 `sessions` 列，避免与执行状态互相覆盖 |

聚合规则（`session_subscription_state(session_id)`）：

```text
无任何订阅行                     → not_subscribed
存在 status='blocked' 的启用订阅  → blocked
存在 status='watching'           → watching
其余（全部 paused）               → paused
```

- `idle` + `watching` 是合法长期状态：空闲监听不产生模型请求。
- 关闭会话窗口不改变任何轴；只有显式"暂停监听"才写 `paused`。
- UI 三轴分别渲染，禁止用 `sessions.status` 推导"是否在监听"。

---

## 7. 记忆范围

### 7.1 枚举与命名空间

| scope | namespace 键 | 可见范围 |
|---|---|---|
| `session` | `session/<session_id>/workbench` | 仅本会话（默认） |
| `collaboration` | `collab/<collaboration_id>/workbench` | 同一协作内成员会话 |
| `agent` | `agent/<agent_id>/workbench` | 同一 Agent 的所有 Session |
| `workspace` | `workspace/<workspace_hash>/workbench` | 同一工作区下显式加入的会话 |

### 7.2 变窄规则

广度排序 `workspace > agent > collaboration > session`。`effective_scope = min(agent.memory_scope, override.memory_scope)`，即 Session 只能把范围收窄，不能自行放宽；放宽需在 Agent 层或显式"共享记忆授权"中完成，并在 UI 标注共享对象。

---

## 8. 事件日志、游标与收件箱

### 8.1 写前日志（write-ahead）

```text
BEGIN IMMEDIATE
  状态变更（turns / deliveries / collaborations / tasks）
  EventJournal.append(conn, event)      -- 同一事务内，分配 seq
COMMIT
EventBus.dispatch(event_with_seq)       -- 事务提交后才 fan-out
```

- 白名单事件（`session_status`、`turn_started`、`turn_finished`、`delivery`、`collaboration`、`tool_call`、`tool_result`、`task`、`subscription_blocked`、`permission_grant`）必须走上述路径。
- `EventBus.emit` 在严格模式下若检测到白名单事件未经 journal 直接派发，抛异常（测试用 `strict_journal=True` 打开）；生产默认记录 `journal_missing` 告警事件。
- journal 写入失败 → 事务回滚 → 不派发 → Turn 标记 `failed_persist`，不重试模型。
- 高频 `assistant_delta`、完整消息正文、工具 stdout 不进 journal。
- 事件日志不是唯一事实来源：`turns/deliveries/collaborations` 仍是事实；启动恢复用它们补齐缺失的 journal 行（`INSERT OR IGNORE`，按 `(kind, object_id)` 去重）。

### 8.2 游标事务与水位

```python
watermark = SELECT COALESCE(MAX(seq), 0) FROM session_events   -- 读事务开始时取一次
rows = SELECT * FROM session_events
       WHERE seq > cursor AND seq <= watermark
         AND (session_id IN sources OR collaboration_id = sub.collaboration_id)
       ORDER BY seq ASC LIMIT 500
for row in rows:                       # 单事务
    if match(row): INSERT OR IGNORE INTO session_inbox(...)
    UPDATE session_subscriptions SET cursor_seq = MAX(cursor_seq, row.seq)
```

- 匹配与不匹配都推进 cursor，避免无限重扫。
- `watermark` 防止读到"seq 已分配但事务未提交"的空洞（SQLite 的 `AUTOINCREMENT` 在回滚后会留下空洞，按 watermark 读不会卡死）。
- 单事务内完成 inbox 写入 + cursor 推进；崩溃则整体回滚，重启重扫同一段，`UNIQUE(subscription_id, event_seq)` 保证不重复。
- 同一会话的事件顺序 = `seq` 升序；`SessionWorker` 串行队列保证执行顺序与入队顺序一致。

### 8.3 去重三层

| 层 | 键 | 作用 |
|---|---|---|
| 投递 | `(collaboration_id, source_turn_id, recipient_session_id)` | 同一协作内不重复投递（已有） |
| 订阅入箱 | `(subscription_id, event_seq)` | 跨重启不重复入箱（已有） |
| 唤醒 | `session_wake_ledger(session_id, wake_key)`，`wake_key = source_turn_id + ':' + kind` | 同一事件经多个协作/订阅到达时，只唤醒一次（§10.8） |

- 被抑制的唤醒仍写 inbox 行，`status='suppressed'`，`error='duplicate_wake'`，供 UI 与审计查看，不丢事件。
- 预算按 `collaboration_id` 分别计量（见 §9），**去重只作用于唤醒，不改变计费归属**。

### 8.4 背压与优先级

- 入队前检查 `COUNT(session_inbox WHERE subscription_id=? AND status='queued')`；`>= max_inbox_pending` 时：`subscription.status='blocked'`、`error='inbox_overflow'`、写 `subscription_blocked` 事件、**停止该订阅入队**，已有 inbox 不删除。
- 协作领取：`session_inbox` 在 `(session_id, status, json collaboration_id, event_seq)` 上建表达式索引 `idx_inbox_collab_event`；启动时 `CREATE INDEX IF NOT EXISTS`，不改变 schema 版本。这是临时兼容措施，不是 Migration 8 的 schema 内容；后续 Migration 9 必须将其正式纳入迁移体系，否则按迁移重建库会缺少该索引。
- 优先级：`session_subscriptions.priority`（大者优先）。同一 Session 的待执行批次按 `(priority DESC, created_at ASC, seq ASC)` 排序。
- 批处理：同一 `batch_window_ms` 窗口内的事件合并为一次唤醒，最多注入 `max_events_per_wake` 条；其余留在 inbox 下一批。
- 限流：`max_wakes_per_minute` 以 60s 窗口统计**唤醒批次数**，不是事件数；每次实际唤醒写一条 `session_events(kind='subscription', status='wake')`，并从 `last_wake_at` 恢复冷却；重启后仍生效；超限不唤醒、只入箱。

### 8.5 历史补读

| 模式 | 行为 |
|---|---|
| `now`（默认） | `cursor_seq = 当前 max(seq)` |
| `seq` | `cursor_seq = backfill_from_seq`，随后按 §8.2 回放 |
| `time` | 先 `SELECT MAX(seq) WHERE created_at < backfill_from_time` 定位，再回放 |

- `backfill_limit` 默认 200，最大 2000；超出部分要求用户二次确认。
- 回放只入 inbox，不直接唤醒；用户确认后由 wake 策略统一处理。

### 8.6 上下文注入控制

唤醒 Turn 的 prompt 只包含：

```text
[事件] kind / 来源 session 名 / 时间 / 执行状态 / 错误摘要（≤200 字）
[匹配] 命中的过滤字段（session 名、事件类型、状态）
[摘要] 服务端生成的单行摘要（≤300 字）
```

禁止注入：完整消息正文、工具 stdout、文件内容、密钥、其他 Session 的 system prompt。需要细节时模型用工具读取（`read_session_summary` 之类），而不是把事件历史整体塞进 prompt。单次注入总长上限 4000 字符。

---

## 9. 多协作的归属与循环控制

| 项 | 规则 |
|---|---|
| Turn → 协作 | `turns.collaboration_id` 单值；一次 Turn 只属于一个协作上下文 |
| Turn → Task | `turns.task_id` 单值；订阅 Turn 必须绑定订阅的 `task_id`，未绑定则**拒绝 wake**（不自动建 Task），并提示先绑定 |
| 预算 | 按 `task_id` 计；多协作各自归属自己的 Task，不合并 |
| 投递 | 以协作边为准，只投递给边指向的会话 |
| 跨协作唤醒 | 由 `session_wake_ledger` 去重（§8.3） |
| 循环 | 每次投递携带 `root_turn_id` 与 `chain_depth`；`chain_depth > max_chain_depth` 或单 Task 投递数 > `max_deliveries` 时阻断，写 `subscription_blocked`，不调用模型 |
| 归属展示 | UI 的会话详情必须显示"当前 Turn 属于哪个协作/任务"，禁止用一个全局"当前协作"覆盖多协作事实 |

---

## 10. Migration 8：补齐 DDL（唯一新增迁移）

> 编号 8 排在既有 6/7 之后；只做加列与建表，不改既有列，保证可回滚（SQLite `DROP COLUMN`，失败则从备份恢复）。

### 10.1 `session_events` 因果链

```sql
ALTER TABLE session_events ADD COLUMN trace_id TEXT;
ALTER TABLE session_events ADD COLUMN correlation_id TEXT;
ALTER TABLE session_events ADD COLUMN causation_id TEXT;
ALTER TABLE session_events ADD COLUMN root_turn_id TEXT;
ALTER TABLE session_events ADD COLUMN chain_depth INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_session_events_trace ON session_events(trace_id, seq);
CREATE INDEX IF NOT EXISTS idx_session_events_root ON session_events(root_turn_id, seq);
```

### 10.2 `turns` 因果链

```sql
ALTER TABLE turns ADD COLUMN trace_id TEXT;
ALTER TABLE turns ADD COLUMN correlation_id TEXT;
ALTER TABLE turns ADD COLUMN causation_id TEXT;
ALTER TABLE turns ADD COLUMN root_turn_id TEXT;
ALTER TABLE turns ADD COLUMN chain_depth INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_turns_root ON turns(root_turn_id);
```

传播规则：`turn.trace_id` 由触发事件继承；`turn.causation_id = 触发事件 event_id`；`turn.root_turn_id` 沿 `causation` 链回溯到首个用户 Turn；`turn.chain_depth = 触发事件.chain_depth + 1`（用户手动 Turn 为 0）。订阅 Turn 另写 `subscription_id`、`inbox_event_id`。

### 10.3 `session_subscriptions` 状态与补读

```sql
ALTER TABLE session_subscriptions ADD COLUMN status TEXT NOT NULL DEFAULT 'watching';
ALTER TABLE session_subscriptions ADD COLUMN status_reason TEXT;
ALTER TABLE session_subscriptions ADD COLUMN backfill_mode TEXT NOT NULL DEFAULT 'now';
ALTER TABLE session_subscriptions ADD COLUMN backfill_from_seq INTEGER;
ALTER TABLE session_subscriptions ADD COLUMN backfill_from_time TEXT;
ALTER TABLE session_subscriptions ADD COLUMN backfill_limit INTEGER NOT NULL DEFAULT 200;
CREATE INDEX IF NOT EXISTS idx_subscriptions_status ON session_subscriptions(status, subscriber_session_id);
```

- `status ∈ {watching, paused, blocked}`；`enabled` 保留为兼容投影：`enabled = (status='watching')`，写入时二者同事务更新。
- `blocked` 必须带 `status_reason ∈ {inbox_overflow, cycle_guard, budget_blocked, auth_expired}`。

### 10.4 Wake 授权凭据

```sql
CREATE TABLE IF NOT EXISTS subscription_wake_grants (
    id TEXT PRIMARY KEY,
    subscription_id TEXT NOT NULL REFERENCES session_subscriptions(id) ON DELETE CASCADE,
    granted_by TEXT NOT NULL,
    grant_kind TEXT NOT NULL DEFAULT 'user',      -- user / policy
    scope_json TEXT NOT NULL DEFAULT '{}',        -- 过滤条件、事件类型白名单
    reason TEXT,
    granted_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_wake_grant_active
    ON subscription_wake_grants(subscription_id) WHERE revoked_at IS NULL;
```

规则：`trigger_mode='wake'` 的订阅若无有效 grant，运行时降级为 `observe` 并写一次 `subscription_blocked(status_reason='no_grant')`，**不报错、不唤醒**。授权是订阅级的长期凭据，不是每次唤醒弹窗确认。

### 10.5 权限提升授权

```sql
CREATE TABLE IF NOT EXISTS permission_grants (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    permission TEXT NOT NULL,                     -- read/write/terminal/dangerous
    granted_by TEXT NOT NULL,
    reason TEXT,
    granted_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT,
    UNIQUE(session_id, permission)
);
```

### 10.6 连接状态

```sql
ALTER TABLE sessions ADD COLUMN connection_status TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE sessions ADD COLUMN connection_detail TEXT;
ALTER TABLE sessions ADD COLUMN last_connected_at TEXT;
```

写入约束：状态词表 `unknown / connecting / reconnecting / connected / disconnected / auth_expired / auth_missing`。只有 Adapter 的真实探测结果可写 `connected`；本地 API 适配器在未探测前保持 `unknown`；Web 页面 DOM 观察失败写 `disconnected`，登录失效写 `auth_expired`；配置缺失写 `auth_missing`；重试前写 `reconnecting`。

### 10.7 不确定 Turn 的人工核验

```sql
CREATE TABLE IF NOT EXISTS turn_verifications (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,                         -- uncertain_effect / crash_mid_turn / adapter_lost
    evidence_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',       -- pending / confirmed_done / confirmed_not_done / abandoned
    resolved_by TEXT,
    resolved_at TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(turn_id)
);
CREATE INDEX IF NOT EXISTS idx_turn_verifications_status ON turn_verifications(status, created_at);
```

规则：启动扫描发现 `turns.status='running'` 且无完成记录 → 置 `uncertain` 并写入本表；`pending` 期间该 Session 的新 Turn 允许执行，但**同一 root_turn 链不再自动投递**；人工选择 `confirmed_done`（按已完成计，不再重试）、`confirmed_not_done`（显式重试一次，计新 Turn）、`abandoned`（终止链）。禁止自动重放。

### 10.8 跨订阅唤醒去重账本

```sql
CREATE TABLE IF NOT EXISTS session_wake_ledger (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    wake_key TEXT NOT NULL,
    event_id TEXT NOT NULL,
    subscription_id TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, wake_key)
);
CREATE INDEX IF NOT EXISTS idx_wake_ledger_created ON session_wake_ledger(created_at);
```

保留 24 小时，定期清理（清理不影响 inbox 与事件日志）。

### 10.9 回滚

每个版本提供 `docs/migrations/down_8.sql`：

```sql
DROP INDEX IF EXISTS idx_wake_ledger_created;
DROP TABLE IF EXISTS session_wake_ledger;
DROP TABLE IF EXISTS turn_verifications;
DROP INDEX IF EXISTS idx_subscriptions_status;
ALTER TABLE session_subscriptions DROP COLUMN backfill_limit;
ALTER TABLE session_subscriptions DROP COLUMN backfill_from_time;
ALTER TABLE session_subscriptions DROP COLUMN backfill_from_seq;
ALTER TABLE session_subscriptions DROP COLUMN backfill_mode;
ALTER TABLE session_subscriptions DROP COLUMN status_reason;
ALTER TABLE session_subscriptions DROP COLUMN status;
ALTER TABLE sessions DROP COLUMN last_connected_at;
ALTER TABLE sessions DROP COLUMN connection_detail;
ALTER TABLE sessions DROP COLUMN connection_status;
DROP TABLE IF EXISTS permission_grants;
DROP TABLE IF EXISTS subscription_wake_grants;
DROP INDEX IF EXISTS idx_turns_root;
ALTER TABLE turns DROP COLUMN chain_depth;
ALTER TABLE turns DROP COLUMN root_turn_id;
ALTER TABLE turns DROP COLUMN causation_id;
ALTER TABLE turns DROP COLUMN correlation_id;
ALTER TABLE turns DROP COLUMN trace_id;
DROP INDEX IF EXISTS idx_session_events_root;
DROP INDEX IF EXISTS idx_session_events_trace;
ALTER TABLE session_events DROP COLUMN chain_depth;
ALTER TABLE session_events DROP COLUMN root_turn_id;
ALTER TABLE session_events DROP COLUMN causation_id;
ALTER TABLE session_events DROP COLUMN correlation_id;
ALTER TABLE session_events DROP COLUMN trace_id;
```

`DROP COLUMN` 失败（旧 SQLite 或被索引引用）时不强行降级，改用备份恢复，并在 `PROGRESS.md` 记录原因。

---

## 11. 备份、演练与验收

### 11.1 备份

- 真实库路径：`%LOCALAPPDATA%\AgentWorkbench\workbench.db`。
- 迁移前备份：`%LOCALAPPDATA%\AgentWorkbench\backups\workbench_pre_migration<N>_<UTC yyyymmddTHHMMSS>.db`。
- 备份后必须 `PRAGMA integrity_check` = `ok`，并记录 `schema_migrations` 版本与关键表行数。
- 迁移失败：关闭连接 → 用备份覆盖 → 重新打开 → 断言版本回到迁移前。

### 11.2 演练

在副本上执行，不在真实库上试：`copy workbench.db → rehearsal.db` → 跑迁移 → 断言：

1. `PRAGMA user_version`/`schema_migrations` 版本正确；
2. `SELECT COUNT(*) FROM sessions WHERE agent_id IS NULL` = 0；
3. `agents` 行数 = 旧 Session 数 + 新建 Agent 数；
4. `turns`/`messages`/`deliveries` 行数与迁移前一致；
5. 每条旧 Session 的快照字段与对应 Legacy Agent 一致。

### 11.3 验收映射

| 要求 | 落点 | 验收方式 |
|---|---|---|
| 多协作并行 | `collaboration_members` 多行 + `signal_hub` 按协作分桶 | 真机：两会话同时建两个协作，双方都收到 |
| 三状态轴 | §6 | UI 截图 + 数据库断言 |
| 事件不丢 | §8.1 | 故障注入：commit 后 kill，重启后 journal 有行 |
| 游标事务 | §8.2 | 注入 inbox 写入异常，断言 cursor 未推进 |
| 跨订阅去重 | §8.3 | 同一 turn 经两协作到达，`session_wake_ledger` 一行、唤醒一次 |
| 因果链 | §10.1/10.2 | 断言 turn.trace_id 链完整、chain_depth 递增 |
| 背压 | §8.4 | 灌 600 条事件，断言 blocked + 不丢 |
| 历史补读 | §8.5 | from_seq 补读 50 条，顺序正确 |
| 上下文注入 | §8.6 | 断言 prompt 不含消息正文 |
| 生命周期 | §12 | 归档/删除/退出三场景 |
| 不确定 Turn | §10.7 | 杀进程后重启，pending 行存在且未自动重跑 |
| 重启续读 | §8.2 | 重启后从 cursor 继续，无重复 Turn |

---

## 12. 生命周期矩阵

| 事件 | 执行 | 订阅 | inbox | cursor | worker |
|---|---|---|---|---|---|
| 关闭窗口 | 不变 | 不变 | 不变 | 不变 | 保留 |
| 归档会话 | 置 idle | 全部 `paused` | 保留 | 保留 | 停止调度，保留实例 |
| 解除归档 | 置 idle | 恢复为归档前状态 | 保留 | 保留 | 按需重建 |
| 删除会话 | — | 级联删除 | 级联删除 | — | 先 stop 再删 |
| 程序退出 | 保留 | 不写入 | 保留 | 保留 | 关闭；重启按 cursor 续读 |
| 协作结束 | 不变 | 该协作订阅默认 `paused` | 保留 | 保留 | 不变 |

---

## 13. 外部适配器连接状态来源

| Adapter | 可观测信号 | 允许的 connection_status |
|---|---|---|
| `pydantic_ai`（API） | 模型探测/请求成功或 HTTP 错误 | `unknown`（未探测）/ `connected` / `disconnected`（鉴权失败为 `auth_expired`） |
| `codex` | app-server 进程与握手 | `connected` / `disconnected` / `auth_expired` |
| `web_playwright` | 页面 DOM/登录态轮询（最小间隔 5s） | `connected` / `disconnected` / `auth_expired` |

禁止：未真实探测就写 `connected`；把"进程存在"当成"页面已登录"；轮询触发模型请求。
