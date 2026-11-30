# 04 · 接口变更记录（新增 FastAPI 契约）

> 旧版没有对外接口（UI 与后端同进程）。迁移新增 HTTP/WS 契约，**按 AppService 现有方法 1:1 映射**，不改变语义。
> 所有接口：`127.0.0.1`，`Authorization: Bearer <token>`，`Content-Type: application/json`，错误统一 `{error:{code,message,detail}}`。

## 0. 通用约定

- 请求头 `X-Trace-Id`（可选）：贯穿日志与事件；响应头回显 `X-Trace-Id`。
- 时间：ISO8601 UTC（与后端 `utc_now()` 一致）。
- 分页：`?limit=&offset=`，返回 `{items:[], total:int}`。
- ID：沿用后端前缀（`ses_/tsk_/tcl_/evt_/mem_...`）。
- 长任务（探测模型、恢复）用同步接口 + 超时；事件通过 WS 广播。

## 1. 系统与生命周期

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/system/health` | `{status:starting\|ready\|degraded, pid, version, started_at, db_version, sessions}` |
| GET | `/system/info` | 数据目录、日志目录、端口、启动参数摘要（不含 token） |
| POST | `/system/heartbeat` | 前端心跳；返回 `{ok, backend_pid, uptime_ms}` |
| POST | `/system/shutdown` | 触发优雅关闭（幂等）；返回 `{ok:true}` 后停止接收新请求 |
| GET | `/system/logs/{category}` | 读取某类日志尾部（`comm\|process\|agent\|tool\|perf\|audit\|crash`，`?limit=`） |
| GET | `/system/logs/trace/{trace_id}` | 跨类按 trace 聚合（前后端同 ID 可查） |
| GET | `/system/crash` | 最近崩溃报告摘要 |

## 2. 模型

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/models?enabled_only=` | `list_models` |
| GET | `/models/api?enabled_only=` | `list_api_models` |
| POST | `/models` | `save_model`（body 含 `api_key` 时加密存） |
| PATCH | `/models/{model_id}` | `save_model`（更新） |
| DELETE | `/models/{model_id}` | `delete_model` |
| POST | `/models/probe` | `probe_model`（真实连通性） |

## 3. Agent 配置

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/agents?include_archived=&search=` | `list_agents` |
| GET | `/agents/{agent_id}` | `get_agent` |
| POST | `/agents` | `create_agent` |
| PATCH | `/agents/{agent_id}` | `update_agent` |
| POST | `/agents/{agent_id}/archive` \| `/unarchive` | `archive_agent`/`unarchive_agent` |
| DELETE | `/agents/{agent_id}` | `delete_agent` |

## 4. Web / Codex 账号

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/web-accounts` | `list_web_accounts` |
| POST | `/web-accounts` | `create_web_account` |
| DELETE | `/web-accounts/{id}` | `delete_web_account` |
| GET | `/web-accounts/{id}/busy` | `web_account_busy` |
| GET | `/codex/accounts` | `codex_accounts` 模块 |
| POST | `/codex/accounts/{id}/login` | 触发登录流程状态 |
| POST | `/codex/ensure-model` | `ensure_codex_model` |
| POST | `/web/ensure-model` | `ensure_web_model` |

## 5. 会话与聊天

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/sessions?include_archived=&search=` | `list_sessions` |
| GET | `/sessions/{id}` | `get_session` |
| POST | `/sessions` | `create_session`（route/model/agent/workspace/prompt/web_account…） |
| PATCH | `/sessions/{id}` | `update_session` |
| POST | `/sessions/{id}/workspace` | `set_session_workspace` |
| GET/POST | `/sessions/{id}/permissions` | `session_permission_grants` / `authorize_session_permission` |
| DELETE | `/sessions/{id}/permissions/{perm}` | `revoke_session_permission` |
| POST | `/sessions/{id}/archive` \| `/unarchive` | archive 系列 |
| DELETE | `/sessions/{id}?mode=archive\|purge&keep_memory=` | `delete_session` |
| POST | `/sessions/{id}/messages` | `send_message` |
| POST | `/sessions/{id}/stop` | `stop_session` |
| GET | `/sessions/{id}/messages?limit=&offset=` | `messages` |
| GET | `/sessions/{id}/tool-calls` | `tool_calls` |
| GET | `/sessions/{id}/events?kind=&limit=` | `execution_events` |
| GET | `/sessions/{id}/pending` | `pending_count` |
| GET | `/sessions/{id}/errors` | `list_turn_errors` / `latest_turn_error` |
| GET | `/sessions/{id}/context` | 组合：session + permissions + subscriptions + peer signals + task + memory context（减少前端往返） |
| POST | `/sessions/{id}/retry` | 重发上一轮（错误卡"重试"） |
| POST | `/sessions/{id}/continue` | 继续新请求（错误卡"继续"） |

## 6. 订阅 / 协作

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/sessions/{id}/subscriptions` | `list_subscriptions(session_id)` |
| POST | `/sessions/{id}/subscriptions` | `create_subscription` |
| PATCH | `/subscriptions/{id}` | `set_subscription_enabled` |
| DELETE | `/subscriptions/{id}` | `delete_subscription` |
| GET | `/sessions/{id}/subscriptions/status` | `subscription_status` |
| GET | `/sessions/{id}/inbox` | `subscription_inbox` |
| GET | `/sessions/{id}/collaborations` | `active_collaborations` |
| GET | `/sessions/{id}/signals` | `signals_for_session` / `peer_signals` |
| GET | `/collaborations` | `list_collaborations` |
| POST | `/collaborations` | `start_collaboration` |
| POST | `/collaborations/{id}/pause` \| `/resume` \| `/stop` \| `/finish` | 对应方法 |

## 7. 任务 / 恢复 / 核验

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/tasks?status=&session_id=` | `list_tasks` |
| GET | `/tasks/{id}` | `get_task` |
| POST | `/tasks` | `create_task` |
| GET | `/tasks/{id}/sessions` \| `/usage` \| `/turns` \| `/deliveries` \| `/budget` \| `/budget-events` | 对应方法 |
| POST | `/tasks/{id}/pause` \| `/resume` \| `/cancel` | 对应方法 |
| GET | `/recovery/uncertain` | `uncertain_deliveries` |
| GET | `/recovery/{delivery_id}/actions` \| `/effects` | `recovery_actions` / `external_effects` |
| POST | `/recovery/{delivery_id}/resolve` | `resolve_uncertain_delivery` |
| GET | `/verifications/pending` | `pending_turn_verifications` |
| POST | `/verifications/{id}/resolve` | `resolve_turn_verification` |

## 8. 监督器

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/supervisors` | `list_supervisors` |
| POST | `/supervisors` | `create_supervisor` |
| PATCH | `/supervisors/{id}` | `update_supervisor` |
| DELETE | `/supervisors/{id}` | `delete_supervisor` |
| GET | `/supervisors/{id}/alerts` \| `/digest` | `supervisor_alerts` / `supervisor_digest` |
| GET | `/sessions/{id}/supervisor` | `supervisor_for_session` |
| POST | `/sessions/{id}/supervisor/question` | `send_supervisor_question` |

## 9. 记忆

| 方法 | 路径 | 映射 |
|---|---|---|
| GET/POST | `/memory/spaces` | `list_memory_spaces` / `ensure_memory_space` |
| GET | `/memory/spaces/{id}` | `get_memory_space` |
| POST | `/memory/spaces/{id}/archive` | `archive_memory_space` |
| GET/POST | `/memory/entries?space_id=&include_deleted=` | `list_memory_entries` / `upsert_memory_entry` |
| GET/PATCH/DELETE | `/memory/entries/{id}` | `read_memory_entry` / `upsert` / `delete_memory_entry`（`?hard=true`） |
| POST | `/memory/entries/{id}/restore` | `restore_memory_entry` |
| GET | `/memory/search?q=&space_kind=` | `search_memory` |
| GET/POST | `/memory/grants` | `list_memory_grants` / `grant_memory_access` |
| DELETE | `/memory/grants/{id}` | `revoke_memory_access` |
| POST | `/memory/grants/prune` | `prune_expired_memory_grants` |
| GET | `/memory/audit?limit=` | `list_memory_access_log` |
| POST | `/memory/spaces/{id}/inherit` | `inherit_memory_entries` |
| GET/POST/DELETE | `/memory/spaces/{id}/members` | workgroup 成员方法 |
| GET/PATCH | `/memory/settings` | `memory_settings` / `update_memory_settings` |
| GET/POST | `/memory/files/{scope}` | `read_memory` / `write_memory`（项目/任务/会话 MEMORY.md） |
| GET | `/memory/files` | `list_memory_records` |

## 9.1 归档记忆（S5 新增）

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/memory/archives` | `deletions.archives()` |
| POST | `/memory/archives/{session_id}/import` | `deletions.import_archive`（body `{target_scope}`） |
| DELETE | `/memory/archives/{session_id}` | `deletions.purge_archive` |

## 10. Harness / 设置

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/harness/budget?task_id=` | `harness_budget_summary` |
| GET | `/harness/usage?by=` | `harness_usage_by` |
| GET | `/harness/guard/events` | `harness_guard_events` |
| GET/PATCH | `/harness/guard/settings` | `harness_guard_settings` / `update_harness_guard_settings` |
| GET/POST | `/harness/settings/{engine}` | `harness_settings_get` / `harness_settings_set` |
| GET | `/settings` | 全量键值 |
| PUT | `/settings/{key}` | `set_setting` |

## 10.1 协作边（S4 新增）

| 方法 | 路径 | 映射 |
|---|---|---|
| GET | `/collaborations/{id}/edges` | `repo.collab_edges.list` → `{source,target,mode}` 列表 |

## 11. WebSocket `/events`

- 连接：`ws://127.0.0.1:<port>/events?token=<token>&session_id=<可选>&kinds=<可选,逗号分隔>`
- 下行消息：`{"type":"event","seq":n,"kind":"text_delta","session_id":"...","data":{...},"ts":"...","event_id":"evt_...","trace_id":"..."}`
- 控制消息：`{"type":"hello","backend_pid":...,"server_time":...}`、`{"type":"ping"}`
- 上行：`{"type":"pong"}`、`{"type":"subscribe","session_id":...}`（简化前端过滤）
- 断线：前端指数退避重连（0.5s→8s，∞），重连后 `GET /sessions` 全量对齐状态（避免丢事件导致状态漂移）。
- 心跳：服务端每 15s 发 ping；30s 无 pong 关闭连接。

## 11.1 前端原生方法通道 `agent_workbench/windows`（S7d 新增，非 HTTP）

| 方法 | 参数 | 返回 | 说明 |
|---|---|---|---|
| `supportsSessionWindows` | — | `bool` | 本构建是否启用独立会话窗口（默认 `false`，`AW_SESSION_WINDOWS=1` 才为 `true`） |
| `openSession` | `{session_id, title, port, token}` | `int` 当前窗口数 | 打开/聚焦独立会话窗口；未启用时返回 `PlatformException(unsupported)` |
| `closeSession` | `{session_id}` | `bool` | 关闭该会话的独立窗口 |
| `listSessions` | — | `List<String>` | 当前已打开窗口的会话 id |

- 后端无新增端点；第二引擎通过 `AttachedBackendSupervisor` 复用主窗口的 `port/token`，**不会**再拉起 Python 进程，退出时也不发 `/system/shutdown`。
## 12. 变更记录

| 日期 | 变更 | 说明 |
|---|---|---|
| 2026-12-01 | 建立契约草案 | S0 设计，S1 实现时以本表为准，实现后补真实样例 |
| 2026-12-01 | S4 新增协作边端点 | 拓扑画布需要真实有向边（含多成员/双向），旧 UI 直接读 repo，REST 补 `GET /collaborations/{id}/edges` |
| 2026-12-01 | S7d 新增原生窗口通道 | `agent_workbench/windows`（supports/open/close/list），默认关闭，见 ISSUE-022 |