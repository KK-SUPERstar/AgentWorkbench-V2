# AgentWorkbench Python 后端架构专项审计

- 审计日期：2026-12-01
- 审计对象：`G:\AgentWorkbench\src\agent_workbench`（Flutter 迁移收尾后的后端）
- 分支 / 快照：`feature/flutter-migration` @ `40d94b6`（工作区干净）
- 审计性质：**只读静态审计 + 可复现的结构化扫描**，未修改任何业务代码
- 规模：88 个模块、20,253 行；API 136 个路由；`pytest` 246 passed / 1 skipped

> 本文所有结论都标注了文件路径、类/函数名与行号。凡属"观察/风险"而非"缺陷"的条目，在问题清单中单独标注类型，不预设现有设计有错。

---

## 0. 一页结论

1. **分层骨架是成立的**：`api → application → runtime → adapters → storage/providers` 方向清晰；模块级强连通分量为 **0**（`artifacts/audit/inventory.json`），没有真正的 import 循环。事件先落盘再分发（`EventBus.emit` → journal append）在关键控制事件上是可靠的。旧 GUI（PySide6/Qt）在 `src/` 内**代码耦合为 0**，只剩 22 处注释/同步假设残留。
2. **问题不在"分层错"，在"层内过载 + 语义重叠"**：`AppService`（1,785 行 / 134 方法）与 `SessionWorker`（1,156 行 / 32 方法）各自吞掉了 5–8 个职责；"记忆"有两套实现；"总线"有三个名字；状态写入点分散在 3 个层。
3. **用户点名的两个组件实际不存在**：`Task Planner` 与 `Hook System` 在源码中**没有任何实现**（`planner|decompose|subtask` 0 命中；`hook` 仅 1 处 docstring）。"Scheduler" 也只是 `asyncio.Semaphore` + 空闲扫描，不是调度器。
4. **最需要先动的是边界，不是功能**：把 `AppService` 按用例域拆分、把 turn 生命周期从 `SessionWorker` 抽出、把记忆收敛为一套、把事件契约收敛为一份目录，这四件事的收益远大于任何新特性。

严重度分布：高 3 项、中 7 项、低 6 项、事实澄清 2 项（详见 §7）。

---

## 1. 审计方法与证据

| 手段 | 说明 | 产物 |
|---|---|---|
| AST 全量解析 | 遍历 88 个模块，提取类/方法/函数、行号、内部 import 边 | `artifacts/audit/scan.py` → `inventory.json` |
| SCC 循环检测 | Tarjan 强连通分量，判定模块级循环 | `inventory.json.cycles`（结果为空） |
| 层间边统计 | 按 `api/application/runtime/...` 聚合跨层 import | `inventory.json.layer_edges` |
| 重名实现扫描 | 同名函数/方法跨模块比对 | `artifacts/audit/duplicates.json` |
| 事件目录提取 | 正则抽取 126 个 `emit()` 站点、47 种 kind | `artifacts/audit/event_kinds.json` |
| 超长函数扫描 | 行数 ≥60 的函数排序，作为复杂度代理指标 | 见 §7 ARCH-02 证据 |
| 定向人工阅读 | 逐层读关键文件并标注行号 | 本文所有 `path:line` |

未做的事：未跑性能剖析、未做运行时追踪、未做依赖注入容器的动态解析。因此涉及"性能"的结论只给结构性判断，不给数字。

---

## 2. 目录结构与模块职责

| 层 | 文件 | 行数 | 实际职责 | 观察 |
|---|---|---|---|---|
| `api/` | 23 | 2,219 | FastAPI 应用、11 个 router（136 路由）、WS 事件推送（`EventHub`）、日志/追踪、鉴权 token、序列化 | 薄，但有 2 处越层（§7 ARCH-11） |
| `application/` | 5 | 2,063 | 用例门面 `AppService`、记忆策略 `MemoryAccessPolicy`、会话删除 `SessionDeletionService`、Codex 账号 | 门面过重（1,785 行占该层 87%） |
| `runtime/` | 15 | 4,595 | 执行内核：`RuntimeManager`、`SessionWorker`、`EventBus`、预算、守卫、副作用、订阅、信号、监督、记忆 | 事实上的"第二应用层" |
| `storage/` | 6 | 3,572 | SQLite 连接、Migration、25 个 Repository、事件日志、订阅/收件箱仓储 | 体量最大，职责最清晰 |
| `adapters/` | 10 | 2,198 | `AgentAdapter` 抽象 + 4 条实现（pydantic_ai / codex / web_agent / web_playwright）、注册表、账号存储 | 反向依赖 runtime（ARCH-12） |
| `providers/` | 6 | 1,393 | 模型规格、工厂、重试、错误分类、探测 | 边界干净 |
| `tools/` | 5 | 544 | 工作区工具、补丁、协作工具、工具上下文 | 干净 |
| `domain/` | 3 | 420 | 实体、枚举 | 干净，无外部依赖 |
| `messaging/` | 2 | 97 | `DurableMessageBus`（delivery 队列） | 实际很薄，真正的投递语义在 `DeliveryRepository` |
| `security/` `utils/` | 6 | 207 | DPAPI、凭据、ID、脱敏 | 干净 |

一句话：**`runtime/` 已经膨胀成第二个 application 层**，而 `application/` 退化成一个巨型门面 + 三个旁支服务。

---

## 3. 现有架构图（基于真实源码）

### 3.1 分层与依赖

```mermaid
flowchart TB
  subgraph T["传输层 api/ (2,219 行, 136 路由)"]
    R1[routers/*.py]
    WS["ws.py → EventHub"]
    ST["state.py RuntimeState"]
  end
  subgraph A["应用层 application/ (2,063 行)"]
    SVC["AppService 1,785 行 / 134 方法"]
    POL[MemoryAccessPolicy]
    DEL[SessionDeletionService]
    CX[CodexAccountController]
  end
  subgraph RT["执行内核 runtime/ (4,595 行)"]
    RM["RuntimeManager 678 行"]
    SW["SessionWorker 1,156 行"]
    EB["EventBus 145 行"]
    BUD[TaskBudgetService / UsageAggregation]
    GRD[ExecutionGuard]
    SE[SideEffectManager]
    SUB[SubscriptionRuntime]
    SIG[CollaborationSignalHub]
    SUP["SupervisorService 406 行"]
    MEM["MemoryService (memory.db)"]
  end
  subgraph AD["适配层 adapters/ (2,198 行)"]
    REG[registry.create_adapter]
    PAI[PydanticAIAdapter]
    CDX[CodexNativeAdapter]
    WEB[WebAgentAdapter / WebPlaywrightAdapter]
  end
  subgraph INF["基础设施"]
    REPO["storage/repositories.py 2,284 行 / 25 类"]
    DB[(SQLite workbench.db)]
    MDB[(SQLite memory.db)]
    PROV[providers/*]
  end

  R1 --> SVC
  WS -. 订阅 .-> EB
  SVC --> RM
  SVC --> POL
  SVC --> DEL
  SVC --> SUP
  SVC --> REPO
  SVC -. 延迟导入 .-> WEB
  RM --> SW
  RM --> EB
  RM --> BUD
  RM --> SUB
  RM --> SIG
  RM --> MEM
  SW --> EB
  SW --> GRD
  SW --> SE
  SW --> REG
  REG --> PAI & CDX & WEB
  PAI -. 反向依赖 .-> AB["runtime/agent_builder"]
  WEB --> PROV
  PAI --> PROV
  REPO --> DB
  MEM --> MDB
  SUP -. settings JSON .-> REPO
```

ASCII 简图（便于无渲染环境阅读）：

```
api/ ─────────────► application/AppService ─────┬──► runtime/RuntimeManager ──► runtime/SessionWorker
 │  (EventHub 订阅)                              │                                  │
 │                                               ├──► storage/Repository ──► SQLite │
 └◄──────────── EventBus ◄───────────────────────┘                                  ├──► adapters/registry
                                                                                    ├──► ExecutionGuard
                                                                                    ├──► SideEffectManager
                                                                                    └──► EventBus
```

### 3.2 运行时对象关系（谁持有谁）

```mermaid
flowchart LR
  SVC[AppService] -->|持有| RM[RuntimeManager]
  SVC -->|持有| SUP[SupervisorService]
  SVC -->|持有| DEL[SessionDeletionService]
  SVC -->|持有| POL[MemoryAccessPolicy]
  RM -->|workers: dict| SW1[SessionWorker A]
  RM -->|workers: dict| SW2[SessionWorker B]
  SW1 -->|manager 反向引用| RM
  RM -->|bus| MB[DurableMessageBus]
  RM -->|signals| SIG[CollaborationSignalHub]
  RM -->|subscriptions| SUB[SubscriptionRuntime]
  RM -->|budget| BUD[TaskBudgetService]
  RM -->|semaphore| SEM{{asyncio.Semaphore 2}}
  SW1 -->|semaphore| SEM
  SW1 -->|adapter| ADP[AgentAdapter]
  SUP -->|service 反向引用| SVC
```

三个真实存在的双向引用：`RuntimeManager ↔ SessionWorker`（manager 持有 workers，worker 持有 manager）、`AppService ↔ SupervisorService`、`SessionWorker ↔ AgentAdapter`。它们不是 import 环，但意味着**生命周期与状态无法单向推导**，任何一方新增字段都要改另一端。

---

## 4. 核心业务调用链（逐行证据）

### 4.1 用户发消息 → Agent 执行 → 前端流式

```
POST /sessions/{id}/messages                     api/routers/sessions.py:141-150
└─ AppService.send_message                       application/service.py:685
   └─ RuntimeManager.submit_user_message         runtime/manager.py:212
      ├─ 校验 session 存在/未归档/非空            runtime/manager.py:213-219
      └─ ensure_worker(session_id)               runtime/manager.py:154
         ├─ new SessionWorker(...)               runtime/manager.py:163-178
         └─ worker.start() → _run_loop           runtime/session_worker.py:143 / 196
            └─ enqueue_user(text)                runtime/session_worker.py:147
               └─ _process(request)              runtime/session_worker.py:310
                  ├─ check_task_budget           runtime/session_worker.py:335 → manager.py:316
                  ├─ turns.create + 写 USER 消息  runtime/session_worker.py:367-429
                  └─ _run_agent                  runtime/session_worker.py:447
                     ├─ memory_context_provider  runtime/session_worker.py:457-465 → service.py:1108
                     ├─ ExecutionGuard           runtime/session_worker.py:492
                     ├─ create_adapter(...)      runtime/session_worker.py:493 → adapters/registry.py:48
                     ├─ adapter.send_message     runtime/session_worker.py:532
                     ├─ adapter.wait_for_completion  runtime/session_worker.py:533
                     └─ on_adapter_event         runtime/session_worker.py:507-530
                        ├─ text_delta → event_bus.emit("assistant_delta")  :513
                        ├─ tool_call → _on_tool_call  :515 / :665
                        └─ tool_result → _on_tool_result  :517 / :784
```

关键事实：

- **执行是"每会话一个 asyncio worker + 一个队列"**，不是任务池；并发上限靠 `RuntimeManager.semaphore`（`manager.py:66`，默认 2，`config.py:53`），在适配器内部 `async with`（`adapters/pydantic_ai.py:145`、`codex_native.py:300`）。
- **Web 适配器完全没有使用该信号量**（`web_agent.py` / `web_playwright.py` 中 `self.semaphore` 出现 0 次），所以"全局最多 2 路推理"对 Web 路线不成立（ARCH-07）。
- 一个 turn 的持久化被切在 `_process` 头部（建 turn）与三个 `_finalize_*` 尾部，中间靠内存字段（`self._current_turn_id`、`self._budget_stop`、`self._tool_fingerprints`…）串起来。

### 4.2 事件 → 持久化 → WebSocket 推送

```
worker/adapter 内任意 emit                        runtime/events.py:80
└─ EventBus.emit
   ├─ trace_provider 注入 trace_id                runtime/events.py:88-95
   ├─ journal.append(...)（同步写 SQLite）        runtime/events.py:101-110
   │   └─ SessionEventRepository.append           storage/event_log.py:116
   └─ _dispatch → listeners（同一线程）            runtime/events.py:135
      ├─ EventHub._on_event                       api/events.py:73 → _fanout :155 → WS
      ├─ ExecutionEventRecorder._on_event         runtime/execution_recorder.py:48 → repo 写库
      ├─ SubscriptionRuntime._on_event            runtime/subscriptions.py:175 → 可能唤醒 worker
      ├─ CollaborationSignalHub._on_event         runtime/signal_hub.py:296
      └─ SupervisorService._on_event              runtime/supervisor.py:148 → 规则评估
```

这里有一个结构性事实：**emit 是同步的，且在 asyncio 线程上**。一次 emit 最多触发 5 个监听者，其中至少 2 个做 SQLite 写（journal + execution recorder），1 个可能调用 `ensure_worker()` 创建新 worker（订阅唤醒）。事件数量大时（`assistant_delta` 每个 token 一次，`session_worker.py:513`）这条链路会直接压在事件循环上。这不是崩溃风险，而是**延迟与尾抖动风险**（ARCH-05）。

### 4.3 协作投递（A2A）

```
RuntimeManager.start_collaboration              runtime/manager.py:412
└─ DurableMessageBus.enqueue                    messaging/bus.py:29
   └─ DeliveryRepository.enqueue_checked        storage/repositories.py:1073
      └─ _notify(session_id) → wake             messaging/bus.py:74 → manager.py:183
         └─ worker.wake_delivery                 runtime/session_worker.py:153
            └─ bus.claim_next → mark_running     messaging/bus.py:85-88
               └─ _process(trigger="collaboration")
```

投递语义（claim / running / completed / failed / **uncertain** / requeue）由 `DeliveryRepository` 承担，`DurableMessageBus` 只是薄封装（97 行）。**"bus"这个名字与 `EventBus` 冲突**（ARCH-06）。

### 4.4 订阅唤醒（事件驱动的被动 Agent）

```
EventBus.emit → SubscriptionRuntime._on_event   runtime/subscriptions.py:175
├─ _matches(sub, event, source_id)              :235
├─ _can_wake(sub)（限流/链深/配额）              :263
├─ _queue_wake → _schedule_pending              :293 / :298
└─ wake 回调 → manager._wake_subscription        runtime/manager.py:188
   └─ worker.enqueue_subscription(ids)           runtime/session_worker.py:159
```

订阅是为数不多**有完整防护**的子系统：批量窗口、每分钟唤醒上限、冷却、链深、inbox 上限、过期（`service.py:704-724` 的参数即证据）。

### 4.5 预算强制

```
轮次内：worker._check_mid_turn_budget(phase)     runtime/session_worker.py:878
        └─ manager.check_task_budget(prov, pause) runtime/manager.py:316
           └─ TaskBudgetService.evaluate          runtime/budget.py:122
              └─ 超限 → pause → tasks.set_status("paused")  runtime/budget.py:173-182
轮次末：manager.on_turn_completed → check_task_budget  runtime/manager.py:231-233
任务级：service.pause_task/resume_task/cancel_task      application/service.py:950/961/997
```

**预算与协作两条路径都会写 task.status**（`budget.py:182`、`service.py:957/995/1004`、`manager.py:280/400/511/526/538/559`），合计 10 处写点，无统一状态机（ARCH-09）。

### 4.6 监督（Supervisor）

```
SupervisorService.__init__ → event_bus.subscribe      runtime/supervisor.py:44
└─ _on_event → 按 target_session_ids 归集            :148-165
   └─ _evaluate_rules（工具失败率/停滞/告警）          :167
      └─ _alert → emit("supervisor_alert")            :216
问询：service.send_supervisor_question → supervisor.ask  application/service.py:1076 → supervisor.py:301
```

监督是**旁路观察者**，不创建第二 runtime（类注释 `supervisor.py:27-33` 明确写了这一点），设计意图清楚；但配置持久化在 `settings` 表的 JSON 里（ARCH-10）。

---

## 5. 数据流 / 事件流 / 状态流

### 5.1 数据流（三类存储并存）

| 存储 | 位置 | 写入者 | 内容 |
|---|---|---|---|
| 主库 `workbench.db` | `storage/database.py` | Repository（25 个类） | 会话、turn、消息、工具调用、协作、投递、任务、预算、记忆 M2/M3、事件日志、订阅 |
| 记忆库 `memory.db` | `runtime/memory.py:36` | `MemoryService` → `SqliteMemoryStore`（pydantic_ai_harness） | project/task/session 的 `MEMORY.md` 式记录 |
| 文件/账号库 | `adapters/web_profiles.py`、`codex_native.py` | 适配器自身 | Web 账号、Codex 线程 |

**两套记忆并存**是最实质的数据一致性风险：`MemoryService`（memory.db）与 M2/M3 的 `memory_spaces/entries/grants`（workbench.db）有各自的作用域模型、各自的读写 API、只有后者有授权与审计。注入时优先走 `service.memory_context`（`session_worker.py:457`），失败才回落 `self.memory.context`（`:468`）。

### 5.2 事件流

- 单一生产者接口 `EventBus.emit`，**47 种 kind / 126 个 emit 站点**（`artifacts/audit/event_kinds.json`）。
- 语义重复示例：`assistant_delta` 与 `text_delta`；`completed` 与 `turn_completed`；`status` 与 `session_status`；`delivery` 与 `dom`。
- 事件无 schema 定义（`RuntimeEvent.data` 是裸 dict），消费方靠 `data.get(...)` 猜字段（`supervisor.py:161`、`api/events.py:114`）。
- 关键控制事件走 journal 同步落盘（`event_log.py:113 accepts()`），非关键事件不落盘——**哪些算关键由 journal 的 `accepts` 决定，而这份清单不在事件目录里**。

### 5.3 状态流

- Session：`SessionStatus`（idle/queued/running/tool/paused/failed）由 worker 的 `_set_status`（`session_worker.py:1109`）与直接 `repo.sessions.set_status`（`:572`）混合写入。
- Turn：`RUNNING → COMPLETED / CANCELLED / FAILED / INTERRUPTED`，终态由 3 个 `_finalize_*` 写。
- Task：`draft/running/paused/cancelled/completed`，10 处写点（见 4.5）。
- Collaboration：由 `CollaborationSignalHub.set_status`（`signal_hub.py:206`）+ `manager` 双写。

**没有状态机模块**：合法迁移规则散落在各调用点的 if/else 里，非法迁移只能靠测试兜。

---

## 6. 专项分析

### 6.1 Application Service

- 1,785 行 / 134 方法 / 单类，覆盖模型、Agent、会话、订阅、协作、任务、预算、监督、记忆、设置、harness 设置 11 个域。
- 与路由近乎 1:1（136 路由 vs 134 方法），说明它主要是**路由的直通层**，而不是用例编排层；真正的事务/编排逻辑反而落在 `RuntimeManager`。
- 存在 12 行直接 SQL（4 条查询 + 1 条 upsert，`service.py:1093/1648/1658/1709/1722/1772/1778`），越过 Repository 抽象。
- 6 处函数内延迟导入 adapters（`service.py:181/345/357/364/369/414/527`），层次方向被运行时绕过。

结论：**它是当前架构最大的单点**——不是因为它做错了什么，而是因为它什么都在做。

### 6.2 Runtime

- `RuntimeManager`（678 行 / 28 方法）：worker 注册表、启动恢复、空闲看门狗、协作中继、预算入口、信号查询。恢复逻辑写得相当扎实（`manager.py:85-110`：中断 turn、running 工具标 uncertain、外部副作用标 uncertain、投递与 inbox 恢复）。
- `SessionWorker`（1,156 行 / 32 方法）：队列、turn 生命周期、适配器装配、工具事件、guard、副作用、审批、预算、记忆注入、连接状态、错误分类。`_run_agent` 单函数 166 行（`session_worker.py:447`）。
- 结论：Runtime 不是"运行时"，它是**执行内核 + 编排 + 部分应用逻辑**。这是本审计认为最值得拆的地方。

### 6.3 Task Planner（事实澄清：不存在）

- 全仓 `planner|decompose|subtask|sub_task` **0 命中**；`plan` 唯一命中是 Codex 账号字段（`application/codex_accounts.py:32`）。
- `Task` 是数据实体（`domain/entities.py`）+ 预算/进度容器（`TaskRepository`），没有拆解、排期、依赖图、重规划。
- `create_task`（`service.py:894`）只做字段校验与写库；没有"计划"产物。

**结论**：产品语汇里的 "Task Planner" 目前不存在。这不是缺陷，而是**命名与实现不一致**——如果路线图里要它，需要新建；如果不要，文档应改口径。

### 6.4 Scheduler（事实澄清：只有信号量 + 轮询）

- 并发：`asyncio.Semaphore(max_concurrent_inference)`（`manager.py:66`），在适配器内获取（pydantic_ai/codex），Web 路线未接入。
- 公平性：无。谁先拿到信号量谁跑；同一会话串行由 worker 单队列保证。
- 定时：`_watchdog_loop` 每 180s 扫 pending（`manager.py:137`、`config.py:61`）。
- 没有优先级队列、没有配额、没有抢占、没有 task 级调度。

**结论**：叫 "Scheduler" 会误导；实际是"每会话串行 + 全局信号量 + 兜底轮询"。

### 6.5 EventBus

- 144 行，职责清楚：订阅、journal、跨线程跳回 loop（`events.py:129-133`）。
- 但把**持久化**放进 emit（`events.py:101`），把**业务反应**（唤醒 worker、规则评估）放进同步监听器，等于让"发事件"变成一个可能写库、可能建 worker 的重操作。
- 47 种 kind 无目录、无 schema、无版本。

结论：机制可用，**契约缺失**。建议保留实现，补 `events/catalog.py`（类型化 + 关键级别 + 消费者声明），并把重监听器改为 `asyncio.Queue` 异步消费。

### 6.6 Hook System（事实澄清：不存在）

- 全仓 `hook` 仅 1 处命中，且是注释里的 "audit hooks"（`runtime/events.py:43`）。
- 没有注册表、没有生命周期钩子（before_turn/after_tool 等都没有作为扩展点暴露）；现有"钩子"能力是以**硬编码调用**形式存在的：`ExecutionGuard.before_tool`（`guard.py:154`）、`SideEffectManager.begin`（`side_effects.py:193`）、`adapter.set_event_handler`（`session_worker.py:530`）。

**结论**：没有 Hook System，只有三处固定插桩点。若未来要做插件化，这是唯一可复用的三个 seam。

### 6.7 Memory

| 维度 | `runtime/memory.py`（memory.db） | M2/M3（workbench.db） |
|---|---|---|
| 存储 | `SqliteMemoryStore`（外部库） | `memory_spaces/entries/grants/access_log/workgroups` |
| 作用域 | project / task / session 字符串前缀 | space 实体 + kind + owner |
| 授权 | 无 | `MemoryAccessPolicy`（`application/memory_policy.py:61`）+ 授权表 + 审计 |
| 注入 | `memory.context()` | `service.memory_context()`（`service.py:1108`） |
| 管理 API | `list_records/read/write/delete` | 29 个 memory 路由 |

两套并存、且注入路径二选一（`session_worker.py:457-472`）。这是**语义重复**，不是简单代码重复：同一件事（"给 Agent 提供长期记忆"）有两个事实来源。

### 6.8 AgentAdapter

- 抽象干净（`adapters/base.py:17`，9 个方法），4 条实现，注册表 60 行（`registry.py`，入口 `create_adapter` :48）。
- 反向依赖：`adapters/pydantic_ai.py` 导入 `runtime/agent_builder.py`（构建 pydantic-ai Agent 的函数在 runtime 侧），造成 adapters → runtime 的倒挂（ARCH-12）。
- Web 路线绕过并发信号量与 `TurnRequest` 语义，靠自己的 `_run`（88 行，`web_agent.py:135`）。

### 6.9 Supervisor

- 406 行，规则引擎 + 事件环形缓冲 + 告警节流 + digest + ask，实现克制（不建第二 runtime）。
- 配置存 `settings["supervisors"]` JSON（`supervisor.py:47-58`），无仓储、无迁移、无并发保护；会话删除时用原生 SQL 直接改这个 JSON（`session_deletion.py:128`）。
- 监督会话本身是普通 session（`supervisor.py:78` 调 `service.create_session`），权限全关——这个设计是对的。

### 6.10 Storage 与 API

- `repositories.py` 2,284 行 / 25 个类，职责单一、命名一致，是整个后端最健康的部分。
- 但 **25 个 Repository 都挂在 `Repository` 门面上**，而 application/runtime 又都能拿到 `repo.db` 直接写 SQL——抽象被自己人凿穿。
- API 层基本是薄转发；仅 `collab.py:102/105` 直接读 `service.repo`，`state.py:72` 读 `storage.migrations`。

### 6.11 旧 GUI 残留耦合（专项）

**代码耦合为 0**：`src/` 全量 `.py` 中 `PySide6|qasync|shiboken|agent_workbench.ui` 仅 1 处命中，且是 `__main__.py:4` 的历史注释（"removal this module launched the PySide6 window; that code is gone"），无 import、无运行期引用。

但**概念残留 22 处**，其中 3 类需要知情：

1. **同步假设**：`adapters/codex_app_server.py:380` "Called from the GUI thread, so it must stay synchronous" —— 这条约束在 Qt 删除后已失去前提，但代码仍是同步阻塞调用。
2. **外部进程契约**：`web_profile_cli.py:3` "GUI 用 QProcess 调它，避免在 Qt 线程里跑 Playwright" —— CLI 入口仍以"被 GUI 子进程调用"为前提设计。
3. **事件桥接注释**：`api/events.py:4` "The Qt UI used to subscribe with a Qt signal; the Flutter UI needs..." —— 说明 `EventHub` 是 Qt→Flutter 的过渡产物，其接口形状（14 个方法、日志镜像）沿袭了 signal/slot 习惯。

结论：**没有可运行的旧 GUI 耦合**，但存在"按 Qt 线程模型写下的同步假设"，属于后续可清理项（ARCH-16），不是当前缺陷。

---

## 7. 问题清单（按严重度）

> 类型：`D`=缺陷/风险，`O`=观察（可接受但需知情），`M`=命名/文档不一致。

### 高

| ID | 类型 | 问题 | 证据 | 影响 |
|---|---|---|---|---|
| ARCH-01 | D | `AppService` 上帝对象，11 个域 / 134 方法 / 1,785 行，与路由 1:1 | `application/service.py:49`；路由 136 个 | 任何域变更都触碰同一文件；单测只能整体构造；review 成本高 |
| ARCH-02 | D | `SessionWorker` 职责过载（队列+生命周期+guard+预算+副作用+审批+记忆+适配器），`_run_agent` 单函数 166 行 | `runtime/session_worker.py:71`（1,156 行/32 方法）、`:447` | 执行路径难以局部替换；并发/取消类 bug 定位困难 |
| ARCH-03 | D | 双记忆体系并存，注入路径二选一，只有一套有授权与审计 | `runtime/memory.py:36`；`application/service.py:1108`；`runtime/session_worker.py:457-472` | 数据可能"写了看不到"，权限模型形同虚设于其中一套 |

### 中

| ID | 类型 | 问题 | 证据 | 影响 |
|---|---|---|---|---|
| ARCH-04 | D | 持久化边界泄漏：application/runtime 直接 SQL（50 行 / 7 文件） | `service.py:1093/1648/1658/1709/1722/1772/1778`；`session_deletion.py` 18 行（20/43/46/63/75/114/117/128/134/143/145/148/150/158/165/171）；`manager.py:68/292`；`budget.py:299/319/378`；`guard.py:266/286/311/344`；`session_worker.py:211/832` | 改表即改业务；无编译期保护 |
| ARCH-05 | D | 事件契约缺失：47 kind、126 站点、裸 dict、同步落库 + 同步 fan-out | `runtime/events.py:80-133`；`event_kinds.json` | 消费方猜字段；token 级事件压事件循环 |
| ARCH-06 | O | 三个 "bus"：`EventBus` / `DurableMessageBus` / `EventHub` | `runtime/events.py:42`、`messaging/bus.py:14`、`api/events.py:42` | 新人误用；文档解释成本 |
| ARCH-07 | D | 全局并发上限对 Web 路线不生效 | `manager.py:66`；`pydantic_ai.py:145`、`codex_native.py:300`；`web_agent.py`/`web_playwright.py` 中 `self.semaphore` 0 次 | 配置项语义失真，可能超额推理 |
| ARCH-08 | M | "Task Planner" 不存在 | `planner|decompose|subtask` 0 命中；`service.py:894` 仅建实体 | 路线图/文档与实现不一致 |
| ARCH-09 | D | 状态多写、无状态机：task.status 10 处写、session.status 双路径 | `budget.py:182`；`service.py:957/995/1004`；`manager.py:280/400/511/526/538/559`；`session_worker.py:572/1109` | 非法迁移只能靠测试兜；审计追踪困难 |
| ARCH-10 | D | Supervisor 配置存 settings JSON，跨模块用原生 SQL 清理 | `supervisor.py:47-58`；`session_deletion.py:128` | 无 schema/迁移/并发保护；删除逻辑与监督内部实现耦合 |

### 低

| ID | 类型 | 问题 | 证据 |
|---|---|---|---|
| ARCH-11 | O | API 局部越层 | `api/routers/collab.py:102/105`；`api/state.py:72` |
| ARCH-12 | O | adapters → runtime 反向依赖 | `adapters/pydantic_ai.py` 导入 `runtime/agent_builder`（`runtime/agent_builder.py:35`） |
| ARCH-13 | D | Turn 收尾三段重复（cancelled/error/failed 各写一遍持久化+事件） | `session_worker.py:906/963/1083`（合计约 300 行） |
| ARCH-14 | O | 24 处函数内延迟导入，层次靠约定 | `service.py` 7 处、`manager.py:157`、`api/server.py:82` 等 |
| ARCH-15 | O | `pending_count` 在 4 层各算一遍 | `service.py:700` → `manager.py:226` → `worker:136` + `DeliveryRepository:1202` + `InboxRepository:554` |
| ARCH-16 | O | 旧 GUI 概念残留 22 处（同步假设、QProcess 契约、signal/slot 注释形），但**零代码耦合** | `codex_app_server.py:380`、`web_profile_cli.py:3`、`api/events.py:4`、`__main__.py:4` |

### 明确不属于问题（避免误判）

- **模块级循环依赖：0**（Tarjan，`inventory.json.cycles=[]`）。看到 "runtime 与 adapters 互相引用" 时不要当成环，它们引用的是不同子模块。
- **事件先落盘再分发**是**有意的正确设计**（`events.py:96-120` 注释与实现一致），不要当成同步阻塞缺陷一并"优化"掉。
- **每会话一个 worker** 对当前规模（本地单机、并发 2）是合理的；不要为了"架构好看"改成线程池/进程池。

---

## 8. 目标架构

### 8.1 分层（目标）

```
api/                 传输：路由、鉴权、序列化、WS 扇出（不做业务判断）
application/         用例：按域拆 6 个服务 + 1 个组合根
  sessions/  tasks/  memory/  collaboration/  supervision/  models/
runtime/             执行内核：Scheduler + TurnLifecycle + Worker + Guard + SideEffects
adapters/            Agent 运行时适配（不依赖 runtime，只依赖 ports）
ports/               协议：EventPublisher / MemoryPort / Clock / Repository 接口
storage/             唯一持久化实现（SQL 是私有的）
events/              catalog.py：事件类型、payload schema、关键级别、消费者声明
```

### 8.2 关键设计决策

1. **单一写入者（single writer）**：`SessionStatus` / `TurnStatus` / `TaskStatus` / `CollaborationStatus` 各由一个状态机模块写，其他层只能发"意图"。
2. **事件目录先行**：`events/catalog.py` 定义 `EventType`（枚举/常量）、payload dataclass、`CRITICAL` 集合、消费者清单；`EventBus.emit` 只接受目录内类型，落库与否由目录决定而不是 journal 的 `accepts` 黑盒。
3. **异步事件管道**：emit 只入 `asyncio.Queue`，由单个 dispatcher 协程做落库 + 分发；UI 扇出与执行记录成为独立消费者，互不阻塞。
4. **记忆收敛为一套**：以 M2/M3（有授权/审计）为唯一事实源，`runtime/memory.py` 降级为"兼容读取器"或直接删除；注入路径只保留 `service.memory_context`。
5. **调度器显式化**：`runtime/scheduler.py` 统一持有并发额度，所有 adapter 通过 `Scheduler.run(coro)` 获取，而不是各自 `async with semaphore`。
6. **Ports 隔离**：runtime 不直接 `repo.db`，只依赖 Repository 协议；`adapters` 不再 import runtime（把 `agent_builder` 下沉到 adapters 或独立 `agent_factory`）。
7. **配置即数据**：Supervisor、harness 设置等从 settings JSON 迁到表（或至少收进一个 `ConfigStore` 端口），删除逻辑通过该端口而不是 SQL。

### 8.3 目标对象图（简）

```mermaid
flowchart TB
  API[api routers] --> APP[application/*Service x6]
  APP --> UC[UseCase 编排]
  UC --> SCHED[runtime/scheduler]
  UC --> REPO[storage repositories]
  SCHED --> WK[TurnLifecycle + SessionWorker]
  WK --> PORTS{ports}
  PORTS --> ADP[adapters]
  PORTS --> EVT[events/dispatcher]
  EVT --> REPO
  EVT --> WS[WS fanout]
  WK --> GUARD & SE
  APP --> MEM[memory service 单一实现]
  MEM --> REPO
```

---

## 9. 分阶段重构路线

原则：**每阶段都可独立上线、可回滚、不改外部 API 契约**；先补护栏（测试/契约），再动结构。

### 阶段 R1（1–2 周）：护栏与目录（不改行为）

- 新增 `events/catalog.py`（先只做登记与校验，不改变 emit 路径）。
- 为 4 个状态字段建立合法迁移表 + 校验函数（只告警不阻断）。
- 补"边界门禁"脚本：`application/`、`runtime/` 内出现 `db.query|db.scalar|db.execute|SELECT |INSERT INTO` 即失败（allowlist 记录当前 50 行命中，只减不增）。
- 抽出 `TurnFinalizer`（把 906/963/1083 三条尾路径合并为一条），行为等价。
- 退出标准：`pytest` 246 全绿 + 新增门禁脚本 0 失败 + 事件目录覆盖 100% emit kind。

### 阶段 R2（2–3 周）：拆门面与运行时

- `AppService` 按域拆：`SessionService`、`TaskService`、`MemoryService(App)`、`CollaborationService`、`SupervisionService`、`ModelService`；保留 `AppService` 作为组合根与兼容门面（内部委托）。
- `SessionWorker` 拆出 `TurnLifecycle`（turn 创建/收尾/状态迁移）与 `ExecutionPipeline`（adapter 装配 + 事件桥接），worker 只保留队列。
- 退出标准：`service.py` < 400 行；`session_worker.py` < 500 行；路由回归 136 条全过；无新增直接 SQL。

### 阶段 R3（2 周）：事件与调度

- emit 改为入队 + 单 dispatcher；`ExecutionEventRecorder`、`EventHub`、`SubscriptionRuntime`、`SignalHub`、`Supervisor` 变为异步消费者。
- `runtime/scheduler.py` 统一并发额度，四个 adapter 全部接入（修 ARCH-07）。
- 退出标准：token 级事件不再同步写库（可用 emit 到落库的延迟指标验证）；Web 路线并发受限于配置值；事件丢失率为 0（对比 journal 计数）。

### 阶段 R4（2–3 周）：记忆与配置收敛

- M2/M3 为唯一记忆源；`runtime/memory.py` 退化为只读兼容层并标注 deprecated。
- Supervisor / harness 配置迁表，删除 `session_deletion.py:128` 的 settings SQL。
- 退出标准：记忆读写只走一套 API；删除会话后无孤儿配置；`grep supervisors` 无 SQL。

> 排期是相对量级，不是承诺。R1 是其它三段的前置，不建议并行跳过。

---

## 10. 回归验收标准

### 10.1 功能回归（必须全绿，任一失败即回滚该阶段）

| 编号 | 验收项 | 判定 |
|---|---|---|
| AC-1 | `pytest -q` | ≥246 passed / 0 failed（重构期间新增测试计入） |
| AC-2 | REST 契约 | 136 条路由 smoke 全通过，响应字段无删改 |
| AC-3 | 真实桌面 | PrintWindow 脚本 `sessions_loaded=true / ui_exit_code=0 / backend_removed=true` |
| AC-4 | 流式对话 | 一次真实轮次产生 `turn_started → assistant_delta* → turn_finished`，前端可见 |
| AC-5 | 工具调用 | 至少 1 次工具调用落库（`tool_calls` 行存在）+ `tool_result` 事件可查 |
| AC-6 | 协作投递 | A→B 消息 `delivery` 状态走完 running→completed，`uncertain` 分支有测试覆盖 |
| AC-7 | 订阅唤醒 | 事件→唤醒→turn 触发，限流/链深生效 |
| AC-8 | 预算 | 轮次内超限暂停、轮次末结算、恢复后续跑，三条路径各 1 例 |
| AC-9 | 崩溃恢复 | 强杀后重启：interrupted turn、uncertain 工具/副作用、pending 投递均被标记并可见 |
| AC-10 | 记忆 | 授权→注入→审计三段可追溯；撤销授权后注入不再包含该 space |

### 10.2 结构门禁（每阶段必须满足）

| 编号 | 门禁 | 阈值 |
|---|---|---|
| SG-1 | 模块级循环依赖 | 0（保持现状） |
| SG-2 | `application/`+`runtime/` 直接 SQL 行数 | 基线 50，不高于上一阶段基线且只减不增 |
| SG-3 | 单文件行数 | `service.py` ≤400（R2 后）、`session_worker.py` ≤500（R2 后） |
| SG-4 | 事件 kind | 100% 在 `events/catalog.py` 登记；未登记即测试失败 |
| SG-5 | 状态写入 | 每个状态字段只有 1 个写入口（R2 后启用） |
| SG-6 | adapter 对 runtime 的 import | 0（R2 后） |

### 10.3 观测指标（建议纳入 perf 日志）

- `event_emit_to_persist_ms` P95（当前无指标，建议先测量再定阈值）
- `turn_queue_wait_ms` P95
- `worker_count` / `pending_deliveries` / `inbox_pending` 每秒快照
- `sqlite_busy` 重试次数

---

## 11. 附录

### 11.1 证据文件

| 文件 | 内容 |
|---|---|
| `artifacts/audit/inventory.json` | 88 模块、import 边、SCC、层间边 |
| `artifacts/audit/event_kinds.json` | 47 种 kind、126 个 emit 站点及行号 |
| `artifacts/audit/duplicates.json` | 90 组同名定义 |
| `artifacts/audit/scan.py` | 可复现扫描脚本（AST） |

### 11.2 复现命令

```powershell
cd G:\AgentWorkbench
.\.venv\Scripts\python.exe artifacts\audit\scan.py
.\.venv\Scripts\python.exe artifacts\audit\kinds.py
.\.venv\Scripts\python.exe artifacts\audit\dups.py
```

### 11.3 审计边界声明

- 本审计**未修改任何业务代码**，未执行 git 写操作。
- 结论全部基于静态阅读与结构化扫描；涉及"应该怎样"的建议是设计判断，不构成对现有实现的否定。
- 若后续仓库有变更，行号可能与本文不一致，请以 `class/函数名 + 语义` 定位，本文已同时给出两者。
