# 消息契约（MESSAGE-CONTRACT）

## 1. 统一 Message DTO

```json
{
  "message_id": "msg_3f7a1c9b2e4d",
  "conversation_id": "group:grp_e4d5954b880190a3",
  "conversation_type": "group",
  "sequence": 42,
  "sender_id": "sess_a1",
  "sender_type": "user",
  "content": "你们俩对一下接口",
  "source_session_id": null,
  "source_turn_id": null,
  "delivery_id": "dlv_9a2c...",
  "target_session_id": null,
  "causation_id": null,
  "client_message_id": "c-1720000000-abc",
  "status": "delivered",
  "metadata": {"mentions": ["sess_b2"], "relay": false},
  "created_at": "2026-12-02T10:00:00.000Z"
}
```

字段语义：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `message_id` | string | 是 | `msg_` + 12 位 hex，全局唯一 |
| `conversation_id` | string | 是 | `group:<group_id>`、`direct:<session_id>`；任务会话规划为 `task:<task_id>`（当前 `task:<session_id>` 是接力 inbox 临时命名，见 §5）；**对外统一此格式**，避免 group/session id 冲突 |
| `conversation_type` | `group` \| `direct` \| `task` | 是 | 由 conversation 主体决定；未知类型在写入前拒绝 |
| `sequence` | int | 是 | 会话内单调递增，从 1 开始，不跳号（删除不回收） |
| `sender_id` | string | 是 | 用户消息为 `user`；Agent 消息为 session_id |
| `sender_type` | `user` \| `agent` \| `system` | 是 | |
| `content` | string | 是 | 原文，不改写、不截断 |
| `source_session_id` | string \| null | 否 | 产出该消息的执行 Session（用户消息为 null） |
| `source_turn_id` | string \| null | 否 | 产出该消息的 Turn；**用户消息必须为 null**（P0 根因在此） |
| `delivery_id` | string \| null | 否 | 该消息对应的投递；非接力消息为 null |
| `target_session_id` | string \| null | 否 | 定向 @ 或接力目标；广播为 null |
| `causation_id` | string \| null | 否 | 触发本消息的上游 message_id |
| `client_message_id` | string \| null | 否 | 客户端幂等键，同会话内唯一 |
| `status` | string | 是 | 消息级状态，见第 3 节 |
| `metadata` | object | 否 | `mentions` / `relay` / `attachments` 等扩展，不得塞业务逻辑 |
| `created_at` | string | 是 | ISO8601 UTC，毫秒精度 |

## 2. 不变量（后端强制，测试必须覆盖）

1. **一次用户发送必产生一条消息**。`POST` 成功返回 201 且 `message_id` 存在，否则返回明确错误码。
2. 用户消息的 `source_turn_id` 恒为 `null`；去重只能作用于 `source_turn_id` 非空（系统派生）的投递。
3. `(conversation_id, sequence)` 唯一；`sequence` 由服务端在事务内分配，调用方不得传入。
4. `(conversation_id, client_message_id)` 唯一；重复提交返回既有消息 + `200`，不新建。
5. 消息一旦写入不可修改 content / sender / sequence，只允许更新 `status`。
6. 群组消息的生命周期**不依赖成员 Session**：成员 session 删除后消息仍在。
7. `delivery_id` 与 `sequence` 无耦合；一条消息可对应 0..N 次投递（重试产生新 delivery 或复用同一条，见 STATE-MACHINE）。

## 3. 消息级 status

`created`（已落库未投递）→ `delivered`（目标已接收）→ `processing`（Agent 已执行）→ `completed`（Turn 完成）

旁支：`failed`、`cancelled`。消息级 status 由其 delivery 状态**升降**而来，无 delivery 的消息直接 `created` 或 `completed`。

## 4. 分页契约

```
GET /conversations/{id}/messages?limit=50&before=<sequence>
→ {"items": [Message...], "has_more": true, "next_before": 38}
```

- `items` 按 `sequence` 升序返回（便于前端直接渲染）。
- `before` 为排他上界；不传取最新 `limit` 条。
- `limit` 默认 50，范围 1–200。
- `has_more` 为服务端判定，前端不得自行推测。

## 5. 兼容

一期 Direct 消息仍走 `messages` 表，`GET /conversations/direct:<session_id>/messages` 内部转读 session 消息并映射为同 DTO（`sequence` 用 `messages.seq`，`message_id` 用 `msg_` + 原 id 派生值并记忆映射）。二期迁移后切换数据源，DTO 不变。

P0 补充：

- 会话类型只允许 `group | direct | task`；`group:<group_id>` 的 ref 必须是 `AgentGroup` id，`group:<gse_...>` 属于早期孤儿数据，由 Migration 24 清理。
- `task:<session_id>` 目前是群组接力注入的临时 inbox 命名，不是任务会话。任务会话统一使用 `task:<task_id>` 前，该命名不得继续扩散。
