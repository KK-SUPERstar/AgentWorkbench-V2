# API 契约（API-CONTRACT）

版本：v1，冻结于 2026-12-02。路由前缀均为 `/api`（与现有 157 条路由一致）。

## 1. conversation_id 形态

| 位置 | 形态 | 例 |
|---|---|---|
| URL 路径 | 裸 id | `/conversations/grp_e4d5954b880190a3/messages` |
| DTO 字段 | 带类型前缀 | `group:grp_e4d5954b880190a3` |

URL 接受三种前缀：`grp_`（群组）、`sess_`（单独会话）、`conv_`（内部 conversation id）。
服务端解析规则固定，前端不需要转换。

## 2. 路由表（新增 5 条）

| 方法 | 路径 | 用途 | 成功码 |
|---|---|---|---|
| POST | `/conversations/{conversation_id}/messages` | 统一发送 | 201（新）/ 200（client_message_id 重复） |
| GET | `/conversations/{conversation_id}/messages` | 游标分页 | 200 |
| GET | `/messages/{message_id}` | 消息详情 | 200 |
| GET | `/messages/{message_id}/deliveries` | 投递记录列表 | 200 |
| POST | `/messages/{message_id}/retry` | 重试失败投递 | 202 |

### POST /conversations/{id}/messages

```json
// request
{
  "content": "你们俩对一下接口",
  "client_message_id": "c-1720000000-abc",
  "mentions": ["sess_b2"],
  "target_session_id": "sess_b2"
}
```

```json
// 201
{
  "message": { /* Message DTO */ },
  "deliveries": [ {"delivery_id": "dlv_...", "target_session_id": "sess_b2", "status": "queued"} ]
}
```

- 群组：写入 `conversation_messages`，按 `speak_order`/mentions 生成 delivery；`mentions` 为空时按现有群组规则（是否接力）。
- 单独会话：写入该 session 的 `messages`（一期兼容路径），返回同一 DTO 形态。
- 错误：`404 conversation_not_found`、`409 conversation_archived`、`422 empty_content`。

### GET /conversations/{id}/messages

Query：`limit`（默认 50，1–200）、`before`（sequence，排他）。

```json
{"items": [...], "has_more": true, "next_before": 38}
```

### GET /messages/{id}

```json
{
  "message": {...},
  "deliveries": [{"delivery_id": "...", "status": "processing", "attempts": 1, "last_error": null, "updated_at": "..."}]
}
```

### POST /messages/{id}/retry

- 仅允许该消息下 `failed` / `uncertain` 的投递重试；其他状态返回 `409 not_retryable`。
- 成功返回 202 + 新投递快照（`status=queued`）。

## 3. 兼容门面（保留，不改语义）

| 旧路由 | 一期实现 |
|---|---|
| `GET /groups/{id}/messages` | 转调 `GET /conversations/{id}/messages`，把 `limit` 映射为 `limit`，无 `before` 时取最新 `limit` 条；响应仍为旧数组形态（前端未切换前不能破坏） |
| `POST /groups/{id}/messages` | 转调统一发送核心，返回旧响应形态 |

**规则**：旧路由内不得再写任何业务逻辑，只做参数/形态映射。

## 4. 现有路由影响

- 新增 5 条，`GET/POST /groups/{id}/messages` 保留（内部实现替换）。
- `frontend/feature-parity.json` 的路由条目与 `gaps` 计数需同步更新，由 B 线在提交内完成。

## 5. 非目标

不做批量发送、不做消息编辑、不做消息删除（一期）。这些能力二期再议。
