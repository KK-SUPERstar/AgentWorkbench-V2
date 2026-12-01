# Web 前端 API / WS 契约摘要

> 事实来源：`src/agent_workbench/api/routers/*.py`、`api/events.py`、`docs/messaging/*.md`。
> 本文件只记录 Web 客户端消费方式；后端字段变更以代码为准。

## 1. 通用

- 基地址：同源（生产）或 Vite 代理（开发）；所有 REST 需要 `Authorization: Bearer <token>`。
- 请求可带 `X-Trace-Id`；响应回传 `x-trace-id`。
- 错误：`{ "error": { "code": "...", "message": "...", "trace_id": "..." } }`，HTTP 404/400/403/401/500。
- 列表：`{ "items": [...] }`（会话消息另含 `total/has_more/next_before`）。
- 时间：ISO-8601 字符串（UTC 或本地带偏移）；前端统一按浏览器本地时区格式化。

## 2. REST 端点（Web 必需）

| 域 | 方法与路径 |
|---|---|
| 系统 | `GET /system/health`、`GET /system/info`、`GET /system/stats`、`GET /system/crash`、`GET /system/logs/{cat}?limit=`、`GET /system/logs/trace/{trace}`、`POST /system/shutdown` |
| 会话 | `GET /sessions?include_archived=&search=`、`GET /sessions/{id}`、`POST /sessions`、`PATCH /sessions/{id}`、`DELETE /sessions/{id}?memory_mode=`、`POST /sessions/{id}/archive`、`POST /sessions/{id}/unarchive?restore_subscriptions=`、`POST /sessions/{id}/workspace`、`GET|POST /sessions/{id}/permissions`、`DELETE /sessions/{id}/permissions/{perm}` |
| 会话运行 | `POST /sessions/{id}/messages`、`POST /sessions/{id}/stop`、`POST /sessions/{id}/retry?turn_id=`、`POST /sessions/{id}/continue` |
| 会话查询 | `GET /sessions/{id}/context`、`/metrics`、`/messages?limit&offset&before&tail`、`/tool-calls`、`/events?kind&limit`、`/pending`、`/errors` |
| 统一消息 | `POST|GET /conversations/{conversation_id}/messages`（Direct=`direct:{sid}`、Group=`group:{gid}`）、`GET /messages/{id}`、`GET /messages/{id}/deliveries`、`POST /messages/{id}/retry` |
| 群组 | `GET|POST /groups`、`GET|PATCH|DELETE /groups/{id}`、`POST /groups/{id}/archive`、`POST|DELETE /groups/{id}/members[/{sid}]`、`POST /groups/{id}/speak-order`、`POST /groups/{id}/workspace`、`GET|POST /groups/{id}/messages`、`POST /groups/{id}/start|pause|resume|stop`、`GET /groups/{id}/progress` |
| 协作/订阅 | `GET /collaborations?session_id=`、`GET /sessions/{id}/collaborations`、`GET /collaborations/{id}/edges`、`POST /collaborations`、`POST /collaborations/{id}/pause|resume|stop|finish`、`GET /sessions/{id}/signals`、`GET|POST /sessions/{id}/subscriptions`、`PATCH|DELETE /subscriptions/{id}`、`GET /sessions/{id}/subscriptions/status`、`GET /sessions/{id}/inbox` |
| 任务/恢复 | `GET|POST /tasks`、`GET /tasks/{id}`、`GET /tasks/{id}/budget|sessions|usage|turns|deliveries|budget-events`、`POST /tasks/{id}/pause|resume|cancel`、`GET /tasks-recovery`、`GET /recovery/uncertain`、`GET /recovery/{did}/actions|effects`、`POST /recovery/{did}/resolve`、`GET /verifications/pending`、`POST /verifications/{turn_id}/resolve` |
| 监督 | `GET|POST /supervisors`、`PATCH|DELETE /supervisors/{id}`、`GET /supervisors/{id}/alerts|digest`、`GET /supervisors/alerts/all`、`GET /supervisors/sessions/{sid}/supervisor`、`POST /supervisors/sessions/{sid}/supervisor/question` |
| 记忆 | `GET|POST /memory/spaces`、`GET /memory/spaces/{id}`、`POST /memory/spaces/{id}/archive|inherit`、`GET|POST|DELETE /memory/spaces/{id}/members[/{sid}]`、`GET|POST /memory/entries`、`GET /memory/entries/{id}`、`DELETE /memory/entries/{id}?hard=`、`POST /memory/entries/{id}/restore`、`GET /memory/search`、`GET|POST /memory/grants`、`DELETE /memory/grants/{id}`、`POST /memory/grants/prune`、`GET /memory/audit`、`GET|PATCH /memory/settings`、`GET /memory/archives`、`POST /memory/archives/{sid}/import`、`DELETE /memory/archives/{sid}`、`GET /memory/files`、`GET|PUT|DELETE /memory/files/{scope}`、`GET /memory/scopes` |
| 模型/Agent/账号 | `GET|POST /models`、`GET /models/api`、`GET|PUT|DELETE /models/{id}`、`POST /models/probe`、`POST /models/ensure/codex|web`、`GET|POST /agents`、`GET|PATCH|DELETE /agents/{id}`、`POST /agents/{id}/archive|unarchive`、`GET|POST /web-accounts`、`DELETE /web-accounts/{id}`、`GET /web-accounts/{id}/busy`、`GET /codex/accounts`、`POST /codex/accounts/login|logout`、`GET /codex/accounts/login/{id}` |
| 设置/Harness | `GET /settings`、`GET|PUT /settings/{key}`、`GET /harness/budget|usage/{scope_kind}/{scope_id}`、`GET /harness/guard/events`、`GET|PATCH /harness/guard/settings`、`GET|PUT /harness/settings/{engine}`、`GET /harness/tools`、`GET /harness/index/{sid}` |
| Web 传输层（本轮新增） | `GET /system/fs/roots`（盘符/主目录）、`GET /system/fs/dirs?path=`（只读目录浏览：仅目录、绝对路径、拒绝 UNC/设备/相对路径、最多 500 项） |

## 3. WebSocket `/events`

连接：`ws://127.0.0.1:<port>/events?token=<token>[&session_id=<sid>][&kinds=a,b]`

### 3.1 信封

```json
// 服务端 → 客户端
{ "type": "hello", "backend_pid": 1234, "clients": 2 }
{ "type": "ping", "ts": 123.4 }          // 客户端应答 { "type": "pong" }
{ "type": "event", "kind": "assistant_delta", "session_id": "ses_x",
  "data": {...}, "ts": 123.4, "occurred_at": "ISO", "event_id": "evt_x",
  "seq": 42, "trace_id": "tr_x" }

// 客户端 → 服务端
{ "type": "pong" }
{ "type": "subscribe", "session_id": "ses_x", "kinds": ["turn_started"] }  // null 取消过滤
```

- 服务端 15s 无事件发 ping；30s 无 pong 断开（4000）。
- `event_id` 全局去重；`seq` 为事件总线序号，用于检测乱序（发现回退时触发一次全量补拉）。

### 3.2 事件 kind → 前端动作

| kind | data 关键字段 | 前端动作 |
|---|---|---|
| `turn_started` | turn_id | 重置 live turn；刷新会话上下文 |
| `assistant_delta` | text | 追加流式文本（rAF 合帧） |
| `assistant_done` / `assistant_interrupted` | text | 定稿文本 |
| `tool_call` / `tool_result` | tool_call{call_id,tool_name,status,args,result_text,error,duration_ms,stdout} | upsert 工具卡 |
| `turn_finished` | status, usage, output_message_id | 关闭 live；非当前会话记未读；刷新消息 |
| `turn_error` | payload{code,message,category,trace_id} | 错误卡；live 停止 |
| `session_status` | status | 就地更新会话状态 |
| `session_created/updated/archived/workspace_changed` | — | 失效 sessions 查询 |
| `workspace_required` | — | 弹工作区选择 |
| `group` / `group.*`（`group.round_completed`、`group.task_completed`） | — | 失效 groups 查询与当前群组消息 |
| `message.*`（created/delivered/acknowledged/processing/completed/failed/cancelled/retrying） | message_id, conversation_id, sequence, delivery_id, turn_id | 更新消息状态缓存；失效对应会话/群组消息 |
| `task` | — | 失效 tasks 查询 |
| `harness_index_started/progress/completed/failed` | scanned/total/error | 索引 chip |
| `harness_file_read_advice` | path, first_line, last_line, version, turn_id | 去重提示 |

## 4. 重连与状态恢复

1. WS 断开：指数退避 0.5/1/2/4/8s（上限 8s），维持 40s 静默看门狗。
2. 重连成功：补拉 `GET /sessions`、`GET /groups`、当前会话 `context` 与首屏消息、当前群组消息与进度。
3. 消息去重键：group = `sequence`；direct = `id`；live 文本只来自 WS，刷新后由 REST 定稿消息替代。
4. 执行不依赖前端：关闭页面只取消 WS 连接；后端 Runtime 与群组接力继续。

## 5. 安全

- token 由 `GET /` 注入的 `window.__AW_BOOTSTRAP__.token` 提供；开发模式用 `VITE_AW_TOKEN`。
- Host 必须为回环地址；有 Origin 时必须同源；WS 握手同规则。
- 前端不缓存 API Key；模型表单 Key 输入只提交，不回显。

## 6. 静态托管与启动

- 生产：`python -m agent_workbench.web`（或 `scripts/start-web.ps1|.cmd`）构建/校验 `web/dist` 后启动 `agent_workbench.api.server --web-dist`，仅监听 `127.0.0.1`。
- `GET /` 返回的 HTML 在 `</head>` 前注入 `window.__AW_BOOTSTRAP__={token,version,mode:"web"}`；CSP 的 `script-src` 用该内联脚本源文本的 sha256 白名单，响应 `no-store`。
- SPA 路由：仅当请求为 `GET/HEAD`、`Accept` 含 `text/html` 且路径属于 UI 页时返回 `index.html`；fetch/JSON 请求仍落到 REST 路由（`/groups`、`/tasks`、`/memory`、`/settings` 不被 SPA 吞掉）。
- `/assets/*` 由静态文件服务提供并附带安全响应头。
- 启动器将进程 token 经环境变量 `AGENT_WORKBENCH_API_TOKEN` 传给子进程；已存在实例时直接复用并输出其地址；后台日志与握手文件位于运行数据目录。
