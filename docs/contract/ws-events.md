# WebSocket `/events` 事件契约

连接：`ws://<host>/events?token=<TOKEN>`（或 `access_token=`，或
`Authorization: Bearer <TOKEN>` 头）。缺失/错误 token → 关闭码 **4401**。

## 帧格式

服务端帧（JSON 文本）：

```json
// 1. hello（连接后首帧）
{"type": "hello", "backend_pid": 4242, "clients": 3}

// 2. 心跳（每 15s；客户端须回 {"type":"pong"}，40s 无 pong → 4000 关闭）
{"type": "ping", "ts": 1730000000.0}

// 3. 事件帧
{"type": "event", "kind": "assistant_delta", "session_id": "s1",
 "data": {"text": "你好"}, "ts": 1730000000.0, "occurred_at": "2026-12-02T10:00:00",
 "event_id": "evt_01H...", "seq": 42, "trace_id": "trace_01H..."}
```

- `occurred_at` 与 `ts` 同值；**前端读 `occurred_at`**（老客户端读 `ts`）。
- `event_id` 幂等去重；`seq` 回归触发一次 resync（拉 REST 增量）。
- 客户端可发 `{"type":"pong"}` 与
  `{"type":"subscribe","session_id":"s1","kinds":["turn_started"]}`。

## kinds 过滤（本次变更）

`/events?kinds=a,b` —— 只允许注册表内事件（`events/catalog.py` 全量，
`api/events.py EVENT_KINDS` 派生）。**未知 kind → 关闭码 4404**，
日志留痕 `comm/ws_rejected reason=unknown_kinds`。
不传 `kinds` → 不过滤（Web 前端 `WsClient` 不传该参数，向后兼容）。

subscribe 消息里的未知 kind 被静默剔除并留痕（不影响连接）。

## 关闭码

| 码 | 语义 | 前端动作 |
|---|---|---|
| 4401 | token 缺失/错误 | 停止重连，提示重新登录 |
| 4403 | web_mode Host 校验失败 | 检查反向代理头 |
| 4404 | kinds 含未知事件（**新增**） | 修正 kinds 参数 |
| 4000 | 40s 未收到 pong | 立即重连并 resync |
| 1000 | 服务端正常关闭 | 按退避策略重连 |

## 事件注册表（kind 全集 = `events/catalog.py`）

控制类（critical，先落库再分发）：`session_status`、`session_connection`、
`session_created/updated/deleted/archived`、`session_permission_granted/revoked`、
`turn_started`、`turn_finished`、`turn_verification`、`tool_call`、`tool_result`、
`collaboration`、`group`、`delivery`、`task`、`subscription`、`subscription_blocked`、
`message.created`、`message.delivered`、`message.processing`、`message.completed`、
`message.failed`、`message.cancelled`、`message.retrying`、`group.round_completed`、
`group.task_completed`、`session_workspace_changed`、`workspace_required`。

观测类（可丢）：`assistant_delta`、`assistant_done`、`assistant_interrupted`、
`message_added`、`turn_error`、`error`、`tool_effect`、
`harness_*`、`supervisor`、`supervisor_alert`、`agent_created/updated/archived/deleted`、
`codex_approval`、`adapter_retry`、`runtime`、`failed`。

payload 形状以 `runtime/events.py` emit 点与 `docs/messaging/EVENT-CONTRACT.md`
为准；adapter 内部 `_emit`（`status/text_delta/thread_status` 等）**不上 Wire**。
