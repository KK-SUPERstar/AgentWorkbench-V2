# Runtime 多 Agent 支撑度评估（对"一套 Runtime 服务多 Agent"方案的核查）

- 日期：2026-12-02
- 核查对象：`src/agent_workbench/runtime/`、`adapters/`、`tools/registry.py`、`domain/entities.py`、`application/service.py`
- 结论：**"共享 Runtime"这一半已经是现状，不用重构；"多 Agent 并发实例"这一半还没有，缺的是执行入口和执行单元，不是 Runtime 复用。**

## 1. 逐层对照

| 理想分层 | 现有实现 | 位置 | 判定 |
|---|---|---|---|
| Runtime（共享执行引擎） | 单进程单例 `RuntimeManager` | `application/service.py:99` | ✅ 已共享 |
| Session | `Session` 实体 + `SessionWorker`（每会话一个串行循环） | `runtime/manager.py:78`、`runtime/session_worker.py:47` | ✅ 有 |
| Agent Instance | `AgentProfile` 只有配置，注释写明 "It never runs and never owns a turn" | `domain/entities.py:46-47` | ⚠️ 只有静态配置，无运行时实例 |
| Orchestrator | 无独立层；群聊靠 `group_ops.py` 确定性轮转 relay | `runtime/group_ops.py` | ❌ 缺 |
| Harness | `ExecutionGuard` + 预算 + 副作用幂等 + `TurnFinalizer` | `runtime/guard.py`、`budget.py`、`side_effects.py` | ✅ 有且挂在每轮 |

共享/隔离的实际边界：

- 共享：`repo`、`event_bus`、`conversations`、`bus`、`memory`、工具注册中心 `default_registry()`、`_TOOL_SEMAPHORE`、推理并发 `semaphore`。
- 隔离：每个 `SessionWorker` 自带队列与一轮内的全部可变状态（`_partial_text`、`_guard`、`_side_effects`、`_current_api_key`、`_finalized_turn_ids`…），见 `runtime/session_worker.py:87-108`。
- 每轮重建执行体：`create_adapter()` 与 `build_agent()` 都是**每次 turn 现造**，deps 由 session 现取（`runtime/execution_pipeline.py:227-262`、`runtime/agent_builder.py:120`）。这是最关键的一条——**没有"长寿命 Agent 对象"需要被复用，也就天然没有跨会话状态污染**。

## 2. 已经做对的三件事

1. **配置与执行分离**：`AgentProfile` 是纯配置（模型、提示词、工具策略、记忆 scope），运行时完全不持有它；`Session` 在创建时把它快照成自己的 `model_config_id / system_prompt / permissions / agent_id`（`domain/entities.py:101-118`）。所以"改 Agent 配置不会污染正在跑的会话"这点已经成立。
2. **故障隔离粒度是会话**：一个 turn 抛异常只终结该会话的 turn（`session_worker.py:241-257` 的 try/finally），不会带走别的会话；取消也是 per-worker（`stop_current`），没有全局停止标志。
3. **并发上限集中收敛**：推理并发由单个 `asyncio.Semaphore` 管（`runtime/manager.py:72`），工具并发由 `_TOOL_SEMAPHORE` 管（`tools/registry.py`），没有散落在各处的自建并发。

## 3. 四个真实缺口（按"挡住目标"的程度排序）

### 缺口 1：没有可 await 的一次性执行入口（挡住 `asyncio.gather` 方案）

现在的执行只能这样触发：

```python
manager.ensure_worker(session_id).enqueue_user(text)   # 入队即返回，不等结果
```

`SessionWorker._run_loop()` 是一个常驻 loop，`_process()` 才是真正的执行体（`session_worker.py:281`）。**没有 `runtime.run(agent, context)` 这种可直接 await 的接口**。你设想的 `await asyncio.gather(runtime.run(a), runtime.run(b), runtime.run(c))` 在当前结构里写不出来——只能"投递三份消息，等三个事件"，而三个 worker 之间没有汇合点。

### 缺口 2：执行单元是 Session，不是 Agent 实例

`workers` 的键是 `session_id`（`manager.py:78`）。这意味着：

- 同一个 AgentProfile 被 3 个会话使用时，是 3 套完全独立的执行，互不知道对方在干什么；
- 想对"同一个 Agent"做并发限制、串行保证、共享私有记忆，**没有挂载点**——现在这些语义只能挂在会话上；
- `AgentProfile.memory_scope` 字段存在，但记忆注入实际按 `session_id` 走（`execution_pipeline.py:211-226`），所以"agent 级私有记忆"目前是名义字段。

### 缺口 3：群聊是"完成即转交"，不是"同轮多发言"

`group_ops.py` 的 relay 逻辑：某个成员 turn **确认 completed** → 把公开输出投递给下一位 → 下一位进自己的队列。语义是严格串行的接龙，`failed / interrupted / cancelled / uncertain` 一律不接力。

所以现在的"群聊"= 串行接力，不是"三个 Agent 同时思考再汇总"。要真并发，需要新增一层"同一 turn 内 fan-out 到 N 个实例、收集 N 份输出、再合并写消息"，现在没有这个数据结构（`Message` 没有多作者同轮的概念，`Turn` 也是单 session 单轮）。

### 缺口 4：worker 不回收，Agent 数量上去会线性吃内存

`workers` 只在 `shutdown()` 里 `clear()`（`manager.py:447`），空闲会话的 `asyncio.Task` + 队列常驻。100 个会话 = 100 个常驻 loop task。真正的 agent 规模话，这里必须补 idle 回收（比如 idle 超过 N 分钟且队列为空就 `shutdown` 该 worker，下次 `ensure_worker` 重建——现在的懒创建逻辑本来就支持重建，`manager.py:161-194`，改造成本很低）。

## 4. 一个被低估的放大风险：SQLite 在事件循环里同步写

`storage/database.py:36` 每次 `connect()` 新开短连接（`check_same_thread=False`，WAL），事务是同步 `sqlite3` 调用。当前并发上限是 2（`config.py` 的 `DEFAULT_MAX_CONCURRENT_INFERENCE = 2`），所以感知不到。一旦真做到 N 个 Agent 并发，每个 turn 都要写 turn/message/tool_call/event 四类行，**同步写会直接卡事件循环**，并发越高越明显。这是扩到 100 Agent 之前必须先解决的，不是可选项。

## 5. 判断：能不能现在就跑起来？

| 场景 | 现状 |
|---|---|
| 3 个 Agent 接力讨论（A 说完 B 说） | ✅ 能，relay 已验证 |
| 3 个 Agent 同时回答同一个问题再汇总 | ❌ 不能，缺 fan-out 与汇合 |
| 100 个 Agent 并存、按需唤醒 | ⚠️ 逻辑上能，但 worker 不回收 + 同步 SQLite 会先撑不住 |
| 同一 Agent 跨会话共享私有记忆 | ❌ 不能，记忆按会话隔离 |

## 6. 建议的演进顺序（每步都能独立验收）

1. **抽 `TurnExecutor`**：把 `SessionWorker._process()` 的执行体提成 `async def run(agent_instance, turn_ctx) -> TurnResult`，worker 只负责排队与状态写入。这一步不改变行为，但让"一次性执行"成为可能，是后面所有并发的地基。
2. **worker 空闲回收**：复用现有懒创建逻辑，加 idle reap，先解决规模问题（改动最小、收益最直接）。
3. **把串行键从 session 提到 agent**：`workers` 之外加一层 `agent_locks: dict[agent_id, asyncio.Lock]`，让"同一 Agent 不并发、不同 Agent 可并发"成为可配置策略。
4. **新增长驻 `Orchestrator`**：群聊先做"发言选择"（轮转 / 指定 / 结论驱动），再考虑 fan-out 并发。现在的 relay 可以作为 Orchestrator 的一种策略实现，不用推倒。
5. **SQLite 写入下沉线程池**（或按会话分库），放在真正放开并发之前做。

这五步都不需要复制 Runtime 代码，也不动 `AgentProfile` 的"纯配置"定位——正是你方案里"创建 Agent 实例和执行上下文，而不是复制 Runtime"的落地路径。
