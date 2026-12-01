# AgentWorkbench Runtime 架构 V2（事件驱动多会话运行时）

- 状态：V1.0 核心架构；Web Agent 为并行 P0，不进入 V1.0 验收门禁
- 日期：2026-11-29
- 关系：在 `Agent工作台_产品开发文档_V1.0.docx` 的单进程桌面基线之上，抽象出统一 Adapter 与有向通信拓扑；不引入 A2A、MCP、中心服务器。

## 1. 三条原则

1. **统一 Adapter**：Runtime 不关心会话背后是 API 模型、Web 登录账号还是本地执行器；差异由 `AgentAdapter` 吸收。
2. **事件驱动**：Agent 完成一次推理后休眠；Runtime 常驻监听队列/事件；新消息到达才唤醒 Agent。禁止模型轮询、禁止额外调度模型。
3. **用户自定义通信拓扑**：会话之间的投递关系是有向图（SQLite 持久化），支持双向、顺序、循环、广播；不写死在代码里。

## 2. 分层

```
PySide6 UI
   │  EventBus（Qt Signal 桥接）
ApplicationService
   │
RuntimeManager（无 Qt 依赖）
   ├── SessionWorker × N（每会话串行队列）
   │      └── AgentAdapter（统一接口）
   │             ├── PydanticAIAdapter   ← V1.0
   │             └── WebPlaywrightAdapter ← V1.1 / 独立 P0
   ├── DurableMessageBus（SQLite deliveries + asyncio 唤醒）
   └── CollaborationGraph（collaboration_members / collaboration_edges）
```

- `runtime/`、`messaging/`、`storage/`、`application/` 不得 import PySide6。
- UI 只订阅 `EventBus`，不直接调用 Adapter。
- 模型 SDK 只出现在 `adapters/pydantic_ai.py` 与 `providers/`，不进入 Runtime 核心。

## 3. AgentAdapter 契约

```python
class AgentAdapter(ABC):
    def set_event_handler(self, handler: Callable[[AdapterEvent], None]) -> None: ...
    async def send_message(self, message: str) -> None: ...
    async def wait_for_completion(self) -> None: ...
    async def get_output(self) -> str: ...
    async def get_status(self) -> str: ...
    async def cancel(self) -> None: ...
```

`AdapterEvent` 统一为 `status / text_delta / tool_call / tool_result / completed / failed / cancelled`。
`PydanticAIAdapter` 把 Pydantic AI 流式事件翻译成这些事件；未来 Web Adapter 把 DOM MutationObserver 事件翻译成同一组事件。

## 4. 会话与拓扑

- `sessions.adapter_type`：`pydantic_ai`（V1.0）或 `web_playwright`（V1.1 验证通过后开放）。
- `collaboration_members`：一次协作的成员集合，支持 N 个会话。
- `collaboration_edges`：`(source_session_id, target_session_id)` 有向边；`forward_mode` 预留 `full | summary`。
- 完成事件只按出边投递；显式图没有出边的会话是终止节点，不再走旧版“回投发起者”兼容逻辑。每条投递有唯一键 `(collaboration_id, source_turn_id, target_session_id)`，重复自动忽略。
- `max_deliveries` 按协作全局计数；广播会一次性产生多条投递，仍受同一预算与停止条件约束。
- 自动接力（relay）与主动通信（active）共用同一消息总线；每个协作只选一种模式，避免重复触发。

## 5. 持续监听与唤醒

- `SessionWorker` 阻塞在 `asyncio.Queue.get()`；空闲时不调用模型、不消耗 token。
- 投递写入 SQLite 后 `asyncio.Event`/队列唤醒目标 worker；数据库是事实来源。
- 应用启动扫描 `queued` 投递并唤醒；`claimed/running` 视为 `uncertain`，不自动重放外部操作。
- 强杀恢复：启动时把未完成 turn 标 `interrupted`，把 running 工具和 `started` 外部副作用标 `uncertain`；人工 `accept/discard/requeue` 写入 `recovery_actions`，replay 必须显式 force。
- Runtime 每 180 秒执行一次 `scan_pending()`，补偿丢失的 asyncio 唤醒；默认值可由 `AGENT_WORKBENCH_IDLE_SCAN_SECONDS` 覆盖。扫描只读 SQLite，不调用模型。
- `ExecutionEventRecorder` 订阅 EventBus，把 turn、tool、command、file_change、test_result、model_output、usage 写入 `execution_events`；原始流式 token 不逐条落库，最终输出以 `model_output` 为准。
- Web Adapter 的“完成”必须综合多个信号（输入已发送、生成中、停止按钮消失、复制按钮可用），不能单靠固定等待。

## 5.1 Task / Turn / Delivery 与记忆

- `tasks` 是完整工作；`turns` 是一次模型推理及工具执行；`deliveries` 是一次 Agent 间投递。三者使用独立 ID，`turns/deliveries/tool_calls/collaborations` 均保留 `task_id`。
- 一个 Task 可关联多个会话（`task_sessions`）、多个 Turn 和多次 Delivery；`pause/resume/cancel` 由 Task 生命周期统一驱动关联协作。
- `external_effects` 记录外部副作用的幂等键、参数哈希、结果与人工处置；进程中断后 `started` 转 `uncertain`，不自动重放。
- 项目记忆路径 `project-<id>/workbench/MEMORY.md`，共享任务记忆 `task-<task_id>/workbench/MEMORY.md`，会话记忆 `session-<session_id>/workbench/MEMORY.md`；路径段不得包含冒号。
- 每轮运行注入项目记忆和当前 Task 的共享记忆；每轮完成将输出摘要追加到 Task 记忆，形成跨会话交接背景。会话历史仍由官方 `SqliteConversationStore` 按 `session_id` 持有，跨模型切换不重建历史。

## 5.2 多 Agent 群组会话（Migration 13，2026-12-01）

- 群组是**协作之上的薄控制器**：`runtime/group_ops.py`（`GroupOpsMixin` 挂入
  `RuntimeManager`），复用 relay 协作、`DurableMessageBus`、`SessionWorker`、
  Task 预算与 EventBus；不新建 Runtime、工具执行器、Turn 状态机或资源调度器。
- 每成员仍是独立 Session（模型配置、角色提示词、私有上下文、工具权限、工作区
  均独立），群组只持有成员目录（`group_members`：role + speak_order）与
  共享元数据（`agent_groups`：目标/策略/最大轮次/自动接力/共享工作区）。
- 接力推进在 `on_turn_completed` 的群组分支：仅**数据库** `completed` 轮次触发
  （failed/interrupted/cancelled/uncertain 不接力）；确定性轮转选下一发言者，
  禁止自触发；同一完成事件幂等去重；`max_rounds` 到限即 ended。
- 状态机四态（R3-A7 落库）：`active` / `paused` / `stopped` / `ended`；`archived`
  是独立标记，不与运行态混用。三条结束路径（单发言者 / 达 max_rounds / 用户停止）
  统一走 `_finish_group(group, reason, status)`：写 status + ended_reason +
  auto_relay=False、关协作 signal（collaboration_id）、emit 一次；已是终态
  直接返回（幂等，重复 stop 不重复写/emit）。
- 用户消息优先：`send_group_message` 投递给下一发言者（无 @）或仅被 @ 成员；
  `pause_group` 只停新投递（≠ 取消当前执行）并写 status=paused；`stop_group`
  才取消轮次并写 status=stopped；`resume_group` / `start_group`(paused) 回 active。
- 事件：`group` 属于 critical（先落库再分发），WS 自动扇出；REST 17 条路由
  全部绑定 Flutter 入口（feature parity 门禁强制）。
- 重启恢复：群组行持久化，`scan_pending` 唤醒 pending 投递，`deliveries`
  唯一约束防止重复消费历史消息。
- 扩展点：R3 Scheduler 可替换 `_next_speaker` 策略（接口不变）；H4 Task Planner
  可生成初始任务与角色；工作组/自动化工作流基于 `agent_groups` 扩展。
- 真实验收：`scripts/acceptance_group_relay.py` 25/25（两真实 Agent + 用户，
  五轮接力/用户输入影响/@ /暂停继续停止/预算/去重/WS/重启恢复）。

### 5.2.1 群组控制器 ↔ Scheduler / EventBus / Hook System 契约（R3-A4）

**调用方向（谁调谁，绝不反向）**

```
Flutter UI ──REST──> api/routers/groups.py ──> CollaborationService ──> RuntimeManager(GroupOpsMixin)
                                                                        │
                                                        on_turn_completed（ExecutionPipeline 单点回调）
                                                                        │
                                                              ┌────────┴─────────┐
                                                              │ DurableMessageBus │ ← 唯一投递通道
                                                              └────────┬─────────┘
                                                                       │ claim/completed/uncertain
                                                              SessionWorker（每成员一个）
                                                                       │
                                                              ExecutionPipeline → AgentAdapter → 模型
```

- 群组控制器**不持有执行器**：不新建 worker、不复制 Runtime 调度逻辑、不直接调模型。
  它只在两个时机动作：① REST 调用（生命周期/成员/消息/控制）；② `on_turn_completed`
  回调（接力推进）。除此之外对 Runtime 零侵入。
- Scheduler（R3 落地后）：只替换 `GroupOpsMixin._next_speaker(group_id, current_session_id)`
  的实现（当前为确定性轮转）。签名与返回语义冻结：`str | None`，None = 无下一发言者
  （单发言者/全 user 群组），群组 ended（经 `_finish_group` 落库）。Scheduler 不获得 worker 句柄、不直接投递。
- EventBus：`group` 事件由 GroupOpsMixin 发出（critical，先落库再分发）；前端消费点
  在 `frontend/lib/core/app_store.dart` `_onSocketEvent`（kind == 'group' → 刷新群组列表
  与当前群组消息流）。群组控制器不订阅其他事件——它不是观察者，避免回环。
- Hook System（H4 落地后）：可在 `create_group` / `_advance_group_relay` 的投递前
  挂 hook（审计/拦截），但 hook 失败不得阻断投递（fail-open，仅留痕），与
  `side_effects.py` 的"审计不阻断"语义一致。

**幂等键（重复调用/重复事件的唯一判据）**

| 动作 | 幂等键 | 存储 |
|---|---|---|
| 接力投递 | `(collaboration_id, source_turn_id, recipient_session_id)` | `deliveries` 唯一约束 + 控制器内存集合 `(group_id, turn_id)` |
| 用户消息投递 | 随机 `delivery_id`（无 source_turn_id） | 同上；同一文本重复发送 = 两条独立消息（不合并） |
| 群组创建 | 客户端请求无幂等键；重复 POST 创建多个群组（前端防重复提交） | — |
| WS 事件 | `event_id` / `seq`（EventBus journal） | 前端按 `turn_id`/`message id` 去重追加 |

**失败语义**

- 轮次 failed/interrupted/cancelled：`on_turn_completed` 分支直接 return，
  不投递、不 ended（用户决定下一步）；错误经 `turn_error` 事件可见。
- 投递 enqueue 失败（协作 paused/ended/超 max_deliveries）：返回 denied，
  WS `group`(relay_skipped) 留痕；群组状态不变。
- 投递 claimed/running 后进程重启：`recover_startup` 降级 uncertain，
  **不自动重放**，人工核验（recovery 链路）——群组接力不因重启重复消费。
- 预算阻塞：`check_task_budget` blocked → 不投递、协作 paused、群组保持
  `auto_relay` 语义；追加预算（人工）后 resume 续跑。
- 前端请求失败：状态三态（加载中/空/失败），失败必须给"重试"，不得渲染成空列表。

**未实现（明确标注）**：R3 Scheduler 策略注入、H4 Task Planner 自动建群、
Hook System 接入——均为扩展点，当前版本未实现。

## 6. 单进程 vs 独立后台进程

V1.0 **保持单进程**：

- `RuntimeManager` 不依赖 Qt；窗口关闭只隐藏 UI，worker 继续运行，托盘可恢复。
- 满足“关闭窗口/最小化/切换桌面不中断任务”，不需要 IPC。
- 文档明确“不引入独立中心服务器/微服务”；额外进程会带来 IPC、生命周期、权限与打包复杂度。

V1.1 若确实需要“GUI 崩溃后任务继续”，再引入本地 supervisor + 命名管道/QLocalSocket；届时不改 Adapter 与消息总线契约。

## 7. Web Agent 的边界（V1.1 / 并行 P0）

- `adapters/web_playwright.py` 已实现通用 `WebPlaywrightAdapter` 与 `WebChatProfile`：DOM 观察、多信号完成、reload 重绑、取消、五方法契约；本地 fixture 验证通过。
- 但 `web_playwright` 未注册进 V1.0 会话；`ApplicationService.create_session` 明确拒绝，UI 显示为不可用。
- 只使用独立浏览器 profile，用户自行登录；不读取/导出 Cookie，不逆向网页接口。
- 需要逐平台验证 DOM 选择器、完成判定、风控/验证码、服务条款。
- 账号资格（个人版可能只有只读 MCP 工具）以实际连接器界面为准。
- 未通过平台 P0 前，不得把“本地 fixture 通过”当作 ChatGPT/Claude 可用。

## 8. 决策记录

- 2026-11-29：采纳统一 Adapter、事件驱动、用户自定义有向拓扑。
- 2026-11-29：V1.0 不实现 Web Agent；Playwright 仅做机制可行性验证。
- 2026-11-29：V1.0 保持单进程；Runtime 代码层与 GUI 解耦，独立进程留 V1.1。
- 2026-11-30：Task/Turn/Delivery 分离；强杀后 `uncertain` 人工处置，不自动重放；项目/共享任务记忆按 Task 注入，Supervisor 继续冻结。
- 2026-11-29：Pydantic AI 只是 `PydanticAIAdapter` 的内部实现，不是产品 Runtime。
- 2026-11-29：执行事件成为监督数据基础；Supervisor 设计为普通 Agent 能力配置，不拆独立进程，不创建子 Agent。V1.0 不实现，见产品文档第 07 章。
