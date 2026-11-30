# 长期记忆系统 M0：现状审计 + 数据模型 + 授权模型

> 阶段：M0（审计 + 数据模型 + Migration 10 + 授权核心判定 + 注入路径强制校验 + 测试）。
> 本阶段不改任何 UI 文件；不引入云端 / 混合存储；Agent 工具路径不暴露任何记忆库能力。

## 1. 现状审计

### 1.1 现有记忆设施

| 位置 | 现状 |
|---|---|
| `runtime/memory.py` `MemoryService` | 包装官方 `pydantic_ai_harness.memory.SqliteMemoryStore`；库文件 `memory_dir()/memory.db`（`config.memory_dir()`，位于数据目录，不在任何工作区内）。官方表 `memory_files(path, content, version)`，路径形如 `<scope>/workbench/MEMORY.md`。 |
| scope 生成 | `project_scope = project-{project_id}`（project_id 取自 `settings.project_id`，默认 `default`）；`task_scope(id) = task-{id}`；`session_scope(id) = session-{id}`。 |
| 服务方法 | `list_records / read / write / delete / context / append_task_handoff`。`context()` 当前只注入「项目记忆 + 共享任务记忆」，上限 6000 字；会话记忆不经过 `context()`。 |
| `application/service.py` | 已有 `list_memory_records / read_memory / write_memory / delete_memory / memory_context / memory_scope_choices`；`_check_memory_editable` 阻止向「正在删除 / 已删除会话」写记忆（用户在途改动，逐字保留）。 |
| `runtime/agent_builder.py` | **不挂载** harness `Memory` capability。授权后的记忆上下文只经 `SessionDeps.memory_context` 拼进 instructions；Agent 侧不注册任何记忆工具（见 §3.4）。 |
| `runtime/session_worker.py` | 每轮推理前调用 `self.memory.context(session_id=..., task_id=...)`，结果放入 `SessionDeps.memory_context`；`agent_builder` 把该块拼进 instructions。 |
| 既有表 / 迁移 | 迁移 1–9。与记忆相关：`session_deletions(session_id, keep_memory, requested_at, completed_at)`、`archived_session_memories(...)`、`permission_grants(id, session_id, permission, granted_by, reason, granted_at, expires_at, revoked_at, UNIQUE(session_id,permission))`。当前最高迁移编号 **9**，本阶段追加 **10**。 |
| 会话 / Agent 字段 | `sessions.memory_enabled`（0/1）、`sessions.memory_scope`（session/agent/workspace/collaboration）；`agents.memory_scope`。 |

### 1.2 现有语义问题（M0 要解决的口径）

1. **无授权概念**：只要 `memory_enabled` 或服务方法被调用，项目 / 任务记忆即被注入；读取没有「默认拒绝 + 人工授权」边界。
2. **双份真相风险**：官方 `memory_files` 既是存储又是注入渲染结果；条目级元数据（来源会话、归属空间、血缘、软删）无处安放。
3. **双份注入链路各自为政**：`MemoryService.context()`（服务层拼接）与 `Memory` capability（harness 自动快照注入 + 自带工具）都可能把历史记忆送进模型，只堵一边无效；F1 已拆除 capability 链路。
4. **scope 口径混杂**：历史上存在 `agent-` / `workspace-` / `collaboration-` namespace；产品口径收敛为三类用户空间：**会话记忆 / 项目记忆 / 工作组记忆**，与模型、API Key、Adapter 解耦。
5. **删除语义粗**：仅有「保留 / 抹除会话专属记忆」布尔，无法区分「抹除专属但保留共享」与「归档全部」。

### 1.3 注入链路（唯一一条，纳入判定）

- **链路 A（服务层拼接）**：`AppService.memory_context(session_id, task_id)` → 策略判定 → 按授权集合取条目渲染 → `SessionDeps.memory_context` → `agent_builder` instructions。
- 原 harness `Memory` capability 链路已拆除：其内置工具与 `inject_memory` 开关无关，挂载即构成读取 / 删除绕过（见 §3.4）。

## 2. 数据模型（Migration 10）

### 2.1 设计原则：条目为事实源，`memory_files` 为注入投影

- **权威侧：`memory_entries`**。条目级事实源，承载归属空间、类型、标题、正文、来源、贡献会话、血缘、软删标记。所有增删改查、授权判定、审计都以本表为准。
- **投影侧：官方 `memory_files`（既有 `memory.db`）**。由 entries 渲染出的 `MEMORY.md` 注入用投影；写入条目后反向同步对应空间的投影文件；条目软删 / 恢复 / 转移后重建该空间投影。投影损坏或缺失不影响事实源，可随时由 entries 重建。
- **哪一侧权威**：读取、搜索、授权、继承、删除一律以 `memory_entries` 为准；`memory_files` 不存独立事实，只做渲染缓存。
- **重建投影的操作**：条目 upsert、软删、恢复、永久删除、inherit/transfer/merge、会话删除清理。

### 2.2 `memory_spaces`（记忆空间）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | 空间标识；会话空间 id = session_id，项目空间 id = project_id，工作组空间 id = workgroup_id |
| `kind` | TEXT NOT NULL | `session` / `project` / `workgroup` |
| `owner_id` | TEXT | 归属：会话空间为 session_id；项目空间为 project_id；工作组空间为 workgroup_id |
| `name` | TEXT | 展示名，可空 |
| `workgroup_id` | TEXT | 工作组空间回填其 workgroup_id；其余为 NULL |
| `status` | TEXT NOT NULL DEFAULT `active` | `active` / `archived` |
| `created_at` | TEXT NOT NULL | ISO UTC |
| `archived_at` | TEXT | 归档时间，未归档为 NULL |

索引：`idx_spaces_kind(kind, status)`、`idx_spaces_owner(owner_id)`。

**scope 字符串映射**（与既有 `MemoryService` scope 前缀兼容）：

| kind | scope 字符串 |
|---|---|
| session | `session-{id}` |
| project | `project-{id}` |
| workgroup | `workgroup-{id}` |

### 2.3 `memory_entries`（条目级事实源）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | 条目 id |
| `space_id` | TEXT NOT NULL | 归属空间（对应 `memory_spaces.id`） |
| `kind` | TEXT NOT NULL DEFAULT `note` | 条目类型：`note` / `handoff` / `fact` / `inherit` 等 |
| `title` | TEXT | 标题，可空 |
| `content` | TEXT NOT NULL | 正文 |
| `source` | TEXT NOT NULL DEFAULT `auto` | `auto`（runtime 自动记录）/ `user`（人工写入）/ `inherit` / `migrate` |
| `contributed_session_id` | TEXT | 贡献该条目的会话 id，可空 |
| `content_hash` | TEXT | 规范化正文 SHA1，merge 去重用 |
| `lineage_id` | TEXT | 血缘：继承 / 转移自的源条目 id，可空 |
| `created_at` | TEXT NOT NULL | ISO UTC |
| `updated_at` | TEXT NOT NULL | ISO UTC |
| `deleted_at` | TEXT | 软删时间；NULL 表示有效 |

索引：`idx_entries_space(space_id, deleted_at)`、`idx_entries_lineage(lineage_id)`、`idx_entries_hash(space_id, content_hash)`。

与 `memory_files` 关系：一个空间对应投影文件 `<scope>/workbench/MEMORY.md`；entries 多行聚合渲染为该文件正文。投影不保留独立条目身份。

### 2.4 `memory_grants`（授权）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | 授权 id |
| `session_id` | TEXT NOT NULL | 被授权会话 |
| `space_id` | TEXT NOT NULL | 授权空间 |
| `permission` | TEXT NOT NULL | `read` / `write` |
| `mode` | TEXT NOT NULL | `once`（单次）/ `timed`（限时）/ `persistent`（持续） |
| `expires_at` | TEXT | 限时过期时间；`once`/`persistent` 为 NULL |
| `revoked_at` | TEXT | 撤销时间；NULL 表示有效 |
| `consumed_at` | TEXT | 单次授权消费时间；消费后置位并视同撤销 |
| `granted_by` | TEXT NOT NULL | 授权来源，默认 `user` |
| `reason` | TEXT | 授权理由，可空 |
| `created_at` | TEXT NOT NULL | ISO UTC |

唯一约束：`UNIQUE(session_id, space_id, permission)`（同一会话对同一空间同一权限只保留一条当前授权；重复授权走 upsert 刷新）。
索引：`idx_grants_session(session_id, revoked_at)`、`idx_grants_space(space_id, revoked_at)`。

**单次（once）消费语义**：一次成功读取注入后，该授权立即置 `revoked_at` + `consumed_at`，并写审计 `revoke`（reason=`once grant consumed`）；再次判定按未授权处理。

### 2.5 `memory_access_log`（审计）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | 审计 id |
| `session_id` | TEXT | 当事会话，可空（系统操作） |
| `space_id` | TEXT | 相关空间，可空 |
| `action` | TEXT NOT NULL | 枚举见下 |
| `entry_id` | TEXT | 相关条目，可空 |
| `reason` | TEXT | 判定 / 操作理由 |
| `source` | TEXT | 触发来源：`policy` / `runtime` / `user` / `inherit` 等 |
| `at` | TEXT NOT NULL | ISO UTC |

`action` 枚举：`inject`（注入成功）、`read`（读取条目）、`denied`（判定拒绝）、`write`（写入条目）、`grant`（授权）、`revoke`（撤销 / 消费）、`migrate`（迁移）、`inherit`（继承）、`export`（导出，预留）、`delete`（删除条目）。

索引：`idx_log_session(session_id, at)`、`idx_log_space(space_id, at)`、`idx_log_action(action, at)`。

### 2.6 `memory_workgroup_members`（工作组成员）

| 字段 | 类型 | 说明 |
|---|---|---|
| `workgroup_id` | TEXT NOT NULL | 工作组（= 工作组空间 id） |
| `session_id` | TEXT NOT NULL | 成员会话 |
| `role` | TEXT NOT NULL DEFAULT `member` | `owner` / `member` |
| `joined_at` | TEXT NOT NULL | 加入时间 |
| `left_at` | TEXT | 退出时间；NULL 表示在组 |

主键：`PRIMARY KEY(workgroup_id, session_id)`。退出成员保留历史行（`left_at` 置位），不物理删除。

### 2.7 `memory_settings`（记忆设置）

| 字段 | 类型 | 说明 |
|---|---|---|
| `key` | TEXT PK | 设置键，如 `auto_record` |
| `value` | TEXT NOT NULL | JSON 编码值 |

与通用 `settings` 表隔离，便于后续记忆策略独立演进。

> 全部新表 `CREATE TABLE IF NOT EXISTS`；**不加外键强约束**（沿用现有仓储风格，引用完整性由服务层保证）；不修改既有表结构，不删改既有迁移。

## 3. 授权模型

### 3.1 判定矩阵（默认拒绝）

| 被授权状态 | 动作 | 会话空间 | 项目空间 | 工作组空间 |
|---|---|---|---|---|
| 无授权 | 读 | 拒绝（denied） | 拒绝（denied） | 拒绝（denied） |
| 无授权 | 写 | 仅可写**本会话自身**空间（自动记录）；其余拒绝 | 拒绝 | 拒绝 |
| once 有效 | 读 | 允许，注入后消费 | 允许，注入后消费 | 允许，注入后消费 |
| once 有效 | 写 | 自身空间允许；他空间需 write grant | 需 write grant | 需 write grant |
| timed 未过期 | 读 / 写 | 按权限允许 | 按权限允许 | 按权限允许 |
| timed 已过期 | 读 / 写 | 拒绝 | 拒绝 | 拒绝 |
| persistent | 读 / 写 | 按权限允许 | 按权限允许 | 按权限允许 |
| 已撤销 | 读 / 写 | 拒绝 | 拒绝 | 拒绝 |

补充规则：

- **超范围写拒绝**：会话不能写归属其他会话的会话空间；不能在无 write grant 时写项目 / 工作组空间。
- **自动记录**：`source='auto'` 的条目可写入自身会话空间；写入不自动获得读取权（写后 `context()` 仍为空，直到人工授权）。
- **空间隔离**：A 项目的 grant 不覆盖 B 项目；工作组 grant 不溢出到项目 / 会话空间。
- **路由优先级**（注入拼接顺序）：工作组 > 项目 > 会话。

### 3.2 判定核心 `MemoryAccessPolicy`

- 位置：`application/memory_policy.py`（全工程仅此一处判定实现）。
- 接口：`decide(session_id, space_id, action, *, entry_id=None, reason=None, source="policy", audit_action=None) -> Decision(allowed, grant_id, reason, ...)`。
- 读：默认拒绝；仅有效 grant 允许；`once` 授权使用后置已消费（撤销 + 审计）。
- 写：自身会话空间自动允许；其余空间需有效 write grant；`once` 写授权同样消费。
- **每次判定写 `memory_access_log`**，包括 denied。

### 3.3 绕过防护（真实边界）

1. **记忆库不在工作区**：记忆数据位于 `memory_dir()` 与主数据库数据目录，不在任何会话工作区内；文件工具根目录被限制在会话工作区，无法经工具读到记忆库路径。
2. **Agent 侧无记忆工具**：`tools/` 与 agent 构建阶段均不注册任何记忆读写 / 搜索 / 删除 / 路径类工具；harness `Memory` capability 整体不挂载（见 §3.4）。记忆读取只通过服务层判定后注入的 instructions 块，Agent 没有任何可调用的记忆入口。
3. **判定在服务层**：授权判定在 `MemoryAccessPolicy`（服务 / 运行时层），不是写进 Prompt 让模型自律；Prompt 中的记忆块只是判定通过后的结果。
4. **审计全覆盖**：注入、读取、拒绝、写入、授权、撤销、迁移、继承、导出、删除均落 `memory_access_log`。
5. **如实标注的不可防边界**：**本机拥有文件系统权限的用户可以直接复制 / 读取 SQLite 数据库文件与记忆库文件，这属于应用层无法阻止的本机访问**；本系统不宣称对本机管理员绝对安全，防护目标是阻止 Agent 越权与跨会话 / 跨空间泄露。

### 3.4 Agent 侧无记忆工具（F1 安全收口）

- **根因**：官方 harness `Memory` capability 自带 `MemoryToolset`，注册 `read_memory` / `search_memory` / `write_memory` / `delete_memory` 四个工具；该工具集是否暴露与 `inject_memory` 开关无关。`inject_memory=False` 只关闭快照注入，不卸载工具集——未授权 Agent 仍可调用工具读取记忆、删除条目，直接违反「默认禁止读取」「Agent 不得删除」。
- **收口方式**：`agent_builder.build_agent` **不挂载** harness `Memory` capability（含 `SqliteMemoryStore` 与 namespace 推导）。授权后上下文继续由服务层 `memory_context()` 经策略判定、工作组 > 项目 > 会话拼接，通过 `deps.memory_context` 进入 instructions。
- **边界确认**：Agent 侧工具集中不得出现上述四个记忆工具；读取入口仅有服务层注入，写入 / 删除 / 授权 / 撤销全部是服务层方法，从未注册为 Agent 工具。
- **测试**：`tests/test_memory_agent_surface.py` 中 `test_agent_exposes_no_memory_tools_unauthorized` / `test_agent_exposes_no_memory_tools_authorized` 遍历 agent 全部工具集（含 capability 嵌套 / wrapped 工具集），断言四个记忆工具缺席，并用 `read_file` 在列作为采集器非空转的对照；`test_memory_block_in_instructions_is_policy_gated` 断言未授权 instructions 不含记忆块、授权后含注入块。

### 3.5 自动记录流水线（F2 功能闭环）

- **触发点**：`SessionWorker` 一轮推理 `turn` 置为 `completed`、消息落库之后，经注入到 Worker 的 `memory_record_provider` 回调调用服务层 `AppService.record_turn_memory(...)`；回调由 AppService.create() 绑定，Worker 不直接持有 AppService。
- **开关**：先读 `memory_settings()["auto_record"]`（默认 `True`）；为 `False` 时直接返回，不写条目。
- **归属（Runtime 决定，Agent 不可指定）**：条目固定写入本会话自身空间（`ensure_memory_space("session", owner_id=session.id)`）；不新建 grant，写入后该条目对注入仍不可见，直到人工授予读取授权。
- **确定性提炼（不调用上游模型）**：
  - `title`：用户消息首行截断 60 字；无文本时记「本轮对话」。
  - `content`：结构化摘要，包含 `turn_id`、用户诉求首行（≤300 字）、助手回复前 500 字（无文本输出记「（本轮无文本输出）」）、本轮工具名去重列表；总长上限 1200 字。
  - 条目 `kind="turn_summary"`、`source="auto"`、`contributed_session_id=actor_session_id=session.id`。
- **投影与审计**：写入后由既有 `_rebuild_projection` 重建该空间投影；审计记 `action="write" source="auto"`。
- **容错**：写入失败（DB 错误等）只发 `error` 事件 / 记日志，不阻断 turn 收尾，不回滚本轮已落库的消息与 turn 状态。
- **测试**：`tests/test_memory_agent_surface.py` 中 `test_record_turn_writes_own_session_summary`（kind/source/归属/摘要字段/审计正确）、`test_auto_record_disabled_writes_nothing`（关闭后无条目）、`test_auto_recorded_entry_is_not_injected_without_grant`（无 grant，`memory_context()` 仍为空）、`test_two_turns_produce_two_independent_entries`（两轮产生两条独立条目）。

## 4. 生命周期口径

- **换模型**：记忆与授权只绑定 Session ID + Space ID，不绑定 model_config_id / API Key / Adapter，换模型后仍然有效。
- **换项目**：保留原项目记忆；新项目空间需重新授权。
- **退出工作组**：撤销该会话对工作组空间的读取 / 写入授权；历史条目保留在工作组空间，不删除。
- **新成员继承**：人工授权后可读继承条目；条目 `lineage_id` 记录来源。
- **删除会话三选一**：
  - `keep`：全部保留（条目、授权、投影）。
  - `purge_session_only`：删除该会话专属空间条目与该会话全部授权；项目 / 工作组共享条目不受影响。
  - `purge_all`：在 `purge_session_only` 基础上叠加归档会话空间；不得误删项目 / 工作组共享。
- **工作组解散**：默认归档工作组空间；成员授权一并撤销，历史条目保留。
- **继承 / 转移 / 合并**：`inherit` 复制条目并保留源条目；`transfer` 复制后源条目软删；`merge` 按 `content_hash` 在目标空间去重。

## 5. 已知限制与后续（不在 M0 范围）

- 云端 / 混合存储未实现；当前全部本地 SQLite。
- 条目级检索为 SQL LIKE，未做向量 / 语义检索。
- 旧 `agent-` / `workspace-` / `collaboration-` namespace 的历史投影不自动迁移到新空间模型，仅保留可读；新条目一律走三类空间。
- 导出 / 分享能力预留审计 action，M0 不开放对应 API。
