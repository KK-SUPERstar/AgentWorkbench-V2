# 状态机契约

## 会话 SessionStatus（`GET /sessions`、`session_status` 事件）

```
idle ⇄ queued ⇄ running ⇄ tool
                 ⇄ paused ⇄ running
running ⇄ failed ⇄ ended
```

| 值 | 语义 | 触发 |
|---|---|---|
| `idle` | 空闲，无在途轮次 | 会话创建 / 轮次终态收尾 |
| `queued` | 消息已入队，等推理信号 | 用户发消息 / 投递唤醒 |
| `running` | 推理轮次进行中 | adapter 开始生成 |
| `tool` | 轮次中工具执行中 | tool_call 事件 |
| `paused` | 人工暂停 | 用户暂停 / 预算阻断（budget_blocked） |
| `failed` | 轮次失败终态 | adapter 错误且不可重试 |
| `ended` | 会话归档/删除 | archive / delete |

事件：`session_status {status, collaboration_id?}` —— critical，先落库再分发。

## 轮次 TurnStatus（`turn_finished` 事件、Turn 记录）

```
queued → running → completed | failed | interrupted | cancelled
```

| 值 | 语义 |
|---|---|
| `queued` | 已建 Turn，等执行 |
| `running` | adapter 执行中 |
| `completed` | 正常完成（usage 落 Turn 记录） |
| `failed` | 结构化失败（`turn_error` 事件带 code/category） |
| `interrupted` | 流中断但已产出部分文本（消息带 `interrupted`/`partial` 元数据） |
| `cancelled` | 用户/系统取消 |

`turn_finished` 事件负载：`{turn_id, status, delivery_id?, message_id?, conversation_id?, sequence?, collaboration_id?, chain_depth?}`。
**注意**：`shutdown`（显式请求或父进程死亡）现为 graceful drain——在途轮次优先跑完
（终态 `completed`）；只有宽限耗尽才强杀发 `cancelled`。**shutdown 后的
`cancelled` 不代表用户取消**（详见 lifecycle.md）。

## 投递 DeliveryStatus（`delivery` 事件、`/recovery/*`）

```
queued → claimed → running → completed | failed | uncertain
```

`uncertain` = 外部副作用结果不明，**禁止静默重放**；恢复动作走
`GET /recovery/{delivery_id}/actions` → `POST .../actions/{action}`。

## 统一消息（R3-MSG）

生命周期：`created → delivered → processing → completed | failed | cancelled`，
失败重试补 `retrying`。载体事件：`message.created / delivered / processing /
completed / failed / cancelled / retrying`（见 `events/catalog.py`）。

`message.completed` 负载含 **`output_message_id`**（R3-MSG 一期新增）：
指向产出消息，前端据此拉取完整输出，避免轮询。

## 协作 CollaborationStatus / Mode

状态：`active | paused | archived | rejected`。
模式：`relay`（只投不执行，完成按出边接力）/ `active`（注册 send_message 工具）。
群组接力只由数据库 `completed` 终态触发；`failed/interrupted/cancelled/uncertain`
一律不接力。
