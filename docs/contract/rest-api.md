# REST API 契约

基址：`http://127.0.0.1:8787/api`（dev 经 Vite 代理；生产同源 `/api`）。
鉴权：除 `/health`、`/info` 外需 `Authorization: Bearer <token>`（WS 同 token）。

## 通用约定

- 列表响应：`{"items": [...], "next_before": "<id|seq|null>"}`。
- 游标分页：`?before=<上页 next_before>` 返回严格更早的记录；`next_before=null` 即末页。
  （`GET /sessions/{id}/messages`、`GET /conversations/{cid}/messages` 已支持。）
- 错误：FastAPI 口径 `{"detail": "..."}` + HTTP 4xx/5xx；参数校验失败 422。
- 时间：ISO-8601 字符串。密钥永不入响应。

## 本次变更接口

### `GET /memory/search?q=...`（修改：q 上限 200）

超长返回 422。真实样例（测试证据 `tests/api/test_input_validation.py`）：

```http
GET /api/memory/search?q=<201 字符>
→ 422 {"detail":[{"type":"string_too_long","loc":["query","q"],"msg":"String should have at most 200 characters","input":"xxx…"}]}

GET /api/memory/search?q=<200 字符> → 200 {"items":[…]}
```

### `POST /web-accounts`（修改：url 必须 http/https）

```http
POST /api/web-accounts {"label":"wb","url":"not-a-url"}
→ 422 {"detail":[{"type":"value_error","loc":["body"],"msg":"Value error, url 必须是合法的 http/https 地址","input":{…}}]}

POST /api/web-accounts {"label":"wb","url":"https://openwebui.example.com"}
→ 200 {"id":"wa_…","label":"wb","url":"https://openwebui.example.com","platform":"open-webui"}
```

### `GET /sessions/{id}/messages`（既有：游标分页，向前端明示）

```http
GET /api/sessions/s1/messages?limit=50            # 最新 50 条
→ {"items":[…50 条…],"next_before":"msg_01H…"}    # 向上翻页用
GET /api/sessions/s1/messages?limit=50&before=msg_01H…
→ {"items":[…更早 50 条…],"next_before":…或 null}
```

### `message.completed` 事件（新增字段 `output_message_id`）

```json
{"type":"event","kind":"message.completed","session_id":"s1",
 "data":{"turn_id":"turn_…","message_id":"msg_…","output_message_id":"msg_out_…",
        "conversation_id":"conv_…","sequence":12,"status":"completed"}}
```

前端适配：`output_message_id` 非空时 `GET /api/messages/{output_message_id}`
拉完整输出；不要轮询 `GET /sessions/{id}/messages`。

## 未变更但前端常踩的面

- `GET /sessions/{id}/events?kind=&limit=`：REST 事件回放（WS 断线补偿）。
- `GET /recovery/{delivery_id}/actions`：uncertain 投递的恢复动作清单。
- `PATCH /sessions/{id}`、`PATCH /agents/{id}`：字段受 Pydantic schema 白名单
  （`SessionPatch`/`AgentPatch`），未知字段 422。
