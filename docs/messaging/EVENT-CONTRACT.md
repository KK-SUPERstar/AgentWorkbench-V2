# 事件契约（EVENT-CONTRACT）

## 1. 事件清单（一期必须发出）

| 事件 | 触发点 | 关键负载 |
|---|---|---|
| `message.created` | 消息落库成功 | conversation_id, message_id, sequence, sender_type |
| `message.delivered` | 目标 Worker 取出并确认接收 | + delivery_id, target_session_id |
| `message.processing` | Turn 开始执行 | + turn_id |
| `message.completed` | Turn 完成 | + turn_id, output_message_id |
| `message.failed` | 投递或执行失败 | + delivery_id, error |
| `message.cancelled` | 投递被取消（成员移除/停止/暂停） | + delivery_id, reason |
| `message.retrying` | 手工重试 | + delivery_id, attempt |

## 2. 公共字段（全部必填）

```json
{
  "event_id": "evt_...",
  "type": "message.created",
  "conversation_id": "group:grp_...",
  "message_id": "msg_...",
  "sequence": 42,
  "occurred_at": "2026-12-02T10:00:00.000Z",
  "delivery_id": null,
  "turn_id": null,
  "payload": {}
}
```

`event_id` 由服务端生成，同一事件重复投递时保持不变（前端按 event_id 去重）。

## 3. 传输

- 走现有 WebSocket 事件通道，`type` 直接作为消息类型的 `event` 字段值。
- 断线重连：客户端携带 `last_sequence`（每会话），服务端补发 `sequence > last_sequence` 的 `message.created`；其他事件不补发，客户端以 `GET /conversations/...` 全量对齐。

## 4. 严格禁止

- 不得用 `message.delivered` 表示"Agent 已执行"（那是 `message.processing` / `message.completed`）。
- 不得只发 `message.created` 而不落库；事件是通知，数据库是事实来源。
- 前端不得在未收到 `message.completed` 时显示"已完成"。
