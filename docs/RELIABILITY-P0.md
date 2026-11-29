# 可靠性补强 P0 验收（强杀、网络故障、Task 实体）

> 历史报告：本文记录 P0 阶段。外部副作用在执行前查询/缓存复用、Task 预算强制和多 Agent 聚合已在 P1 实现，最新边界与证据见 `docs/RELIABILITY-P1.md`。本文第四节的“仅审计、尚未缓存短路”不再代表当前实现。

时间：2026-11-30
分支：`main`
范围：不开发 Supervisor；冻结统一 `AgentAdapter`、Message Bus、通信拓扑；仍为单进程桌面架构。

## 一、结论

本轮把“正常退出后重启”推进到“运行中强杀后的真实恢复”，并把 `uncertain` 从数据库状态升级为可人工处置的恢复流程。真实网络故障不再只覆盖关闭端口，而是分别触发 DNS 解析失败、TLS 握手中断和请求已发送但响应丢失。Task、Turn、Delivery 已经使用独立 ID，并保留旧协作数据的兼容迁移。

| 项目 | 结果 | 证据 |
|---|---|---|
| 真实进程强杀 | 通过 | `artifacts/acceptance/p0_kill.json` |
| `uncertain` 不自动重放 | 通过 | 同上；`uncertain_auto_claimed=null` |
| 人工核验与恢复动作 | 通过 | `recovery_actions` 记录 `accept`，外部副作用转 `accepted` |
| DNS 失败 | 通过 | `gaierror: [Errno 11001] getaddrinfo failed` |
| TLS 中断 | 通过 | `EndOfStream`（握手未完成连接被关闭） |
| 请求已发送/响应丢失 | 通过 | `RemoteProtocolError: Server disconnected without sending a response` |
| 网络恢复后继续 | 通过 | 三次故障后同一会话均由真实 DeepSeek 返回记忆令牌 |
| Task/Turn/Delivery 独立 ID | 通过 | `p0_kill.json.task_ids` 四个 ID 全部为同一独立 Task |
| Task 暂停/恢复/取消 | 通过 | `task_lifecycle` 与 `tasks.finished_at` |
| 迁移 4 兼容旧数据 | 通过 | 临时 v3 数据库回填 legacy Task；真实库备份后 2→4 |

## 二、强杀恢复语义

强杀测试使用真实 DeepSeek 会话，模型调用 `run_command` 启动 180 秒 PowerShell 循环。父进程在工具已进入 `running` 后执行：

```text
taskkill /PID <child> /F /T
```

子进程同时持有三种真实数据库状态：一个运行中的 turn/tool、一个 `running` 的 delivery、一个 `paused` 协作下的 `queued` delivery。新进程启动后：

- turn：`running` → `interrupted`，错误写明“应用上次退出时该轮次未完成，需人工确认”；
- tool_call：`running` → `uncertain`；
- external_effect：`started` → `uncertain`；
- delivery：`claimed/running` → `uncertain`，`claim_next()` 返回 `None`，不会被 watchdog 或启动扫描自动重放；
- queued delivery：保持 `queued`，未丢失，也未被执行；
- 人工 `accept` 后 delivery 转 `completed`，对应外部副作用转 `accepted`，`recovery_actions` 保留操作者、备注、前后状态和时间。

关键证据（摘自 `p0_kill.json`）：

```json
{
  "turn.status": "interrupted",
  "tool.status": "uncertain",
  "external_effect.status": "uncertain",
  "running_delivery.status": "uncertain",
  "queued_delivery.status": "queued",
  "uncertain_auto_claimed": null,
  "recovery_actions_after[0].action": "accept"
}
```

本轮最终证据 ID（P1 回归后）：Task `task_6037baa1074b5cba`、Turn `turn_8265cfb852af48a1`、Effect `fx_f192237b8e9cddfe`、Delivery `dlv_p0_running`、Queued `dlv_p0_queued`。

## 三、网络故障注入

故障均在真实 HTTP 客户端与真实模型配置下发生，不是 mock 响应：

| 故障 | 注入方式 | 真实错误链 |
|---|---|---|
| DNS | `http://agent-workbench-nonexistent.invalid` | `ConnectError` → `gaierror [Errno 11001] getaddrinfo failed` |
| TLS | 本地 TCP listener 接收 ClientHello 后关闭，base_url 为 `https://127.0.0.1:<port>` | `ConnectError` → `EndOfStream` |
| 响应丢失 | 本地 HTTP listener 读取完整请求体后关闭，不回响应 | `RemoteProtocolError: Server disconnected without sending a response` |

每次故障后把同一会话切回真实端点，模型均返回故障前写入的项目/会话令牌，证明：

- 失败的 turn 不会污染后续上下文；
- 同一 `session_id` 的 `SqliteConversationStore` 历史可跨端点、跨供应商继续；
- 模型请求超时/断连被记录为真实 `failed` turn，而不是静默成功。

证据：`artifacts/acceptance/p0_network.json`，共 7 个 turn（1 个基线、3 个故障、3 个恢复）。

## 四、外部副作用幂等与审计

新增 `external_effects` 表，记录：

- `idempotency_key`（唯一）：`delivery_or_turn + call_id + tool_name + args_hash`；
- `delivery_id / turn_id / task_id / tool_call_id`；
- `status`：`started / succeeded / failed / denied / uncertain / accepted / discarded / requeued`；
- `args_hash`、结果摘要、错误、创建/更新时间。

当前接入 `write_file`、`apply_patch`、`run_command`。工具开始时写 `started`，结果返回后写终态；进程重启时 `started` 统一转 `uncertain`。人工恢复动作会同步更新这些副作用状态，避免 UI 永远停留在未知。

已知边界：本轮实现了执行记录和人工处置，尚未在工具执行前用缓存结果短路重复调用；同一 `call_id` 的重复事件会被唯一键识别，但真正阻止重复外部操作仍需在工具层加“执行前查询 + 结果复用”。这是下一轮 P0 的剩余项，不能把当前实现宣称为完全幂等。

## 五、Task / Turn / Delivery

- `tasks`：独立生命周期、标题、目标、状态、owner、约束、预算、进度、验收、开始/结束时间。
- `task_sessions`：一个 Task 可关联多个会话，角色为 owner/member。
- `turns.task_id`、`deliveries.task_id`、`tool_calls.task_id`、`collaborations.task_id`：分别保留来源关系。
- 一个 Task 可关联多个会话；数据模型允许一个 Task 下存在多个 Turn 和多次 Delivery。本轮强杀证据实际覆盖 3 个会话、1 个 running turn 和 2 次 Delivery（1 次 running、1 次 queued），未覆盖多轮完成态。
- 每个新协作自动创建一个 Task；旧协作迁移为 `task_legacy_<collaboration_id>`。
- 支持 `pause_task`、`resume_task`、`cancel_task`；暂停会暂停关联协作，恢复会重新唤醒，取消会停止协作并结束 Task。
- 投递达到最大轮数时，协作结束并同步完成 Task。
- 重启时已执行/运行中的 turn 标 `interrupted`，Task 保留原 ID；人工恢复投递后可继续。

## 六、迁移 4

迁移内容：

- 新建 `tasks`、`task_sessions`、`recovery_actions`、`external_effects`；
- `turns/deliveries/tool_calls/collaborations` 增加 `task_id`；
- 旧 `collaborations` 回填 legacy Task、`task_sessions`，并回填 turns/deliveries/tool_calls 的 `task_id`；
- 索引：Task 状态/owner、task_sessions session、recovery delivery、external effect delivery/turn。

迁移记录：

- 临时 v3 数据库插入旧协作/成员/turn/delivery 后执行迁移，版本到 4，legacy Task 和所有 `task_id` 回填正确。
- 真实本地库迁移前备份：`.acceptance/workbench_pre_migration4.db`；
- 真实库 `schema_migrations` 从 2 升到 4，`collaborations.task_id IS NULL` 为 0；
- 迁移后 `AppService.create()` 成功构造。

## 七、测试与代码

- `pytest -q`：29 passed。
- 新增/修改：
  - `storage/migrations.py`：迁移 4；
  - `domain/entities.py`、`domain/enums.py`：Task/RecoveryAction/ExternalEffect、`interrupted`；
  - `storage/repositories.py`：Task/Recovery/ExternalEffect 仓储与恢复动作；
  - `runtime/session_worker.py`：真实错误链、外部副作用记录、Task 传递；
  - `runtime/manager.py`：Task 生命周期、恢复语义；
  - `runtime/memory.py`：项目/共享任务记忆；
  - `ui/task_dialogs.py`、`ui/memory_dialog.py`：任务/恢复/记忆管理；
  - `scripts/acceptance_p0_kill.py`、`acceptance_p0_network.py`、`acceptance_p1_memory.py`。

## 八、未完成

- 工具执行前缓存短路（完全幂等）未做；
- Task 的多协作聚合 UI、任务预算执行未做；
- 上下文压缩的手动触发与压缩事件留档未做；
- Supervisor 仍按用户要求冻结，不进入本轮开发。
