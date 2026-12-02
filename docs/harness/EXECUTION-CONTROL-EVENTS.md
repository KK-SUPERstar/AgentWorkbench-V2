# Execution Control Plane — 事件协议 + 前端接入指南 + Mock 数据（H4）

## 一、实时事件（WS /events，复用 EventBus + 鉴权）

统一帧：`{"type":"event","kind":<kind>,"session_id":...,"data":{...},"ts","occurred_at","event_id","seq","trace_id"}`
- `event_id` 去重；`seq` 断线回归检测；未知 kind 前端安全忽略（catalog 登记全集见 `events/catalog.py`）。

| kind | 触发时机 | payload 要点 |
|---|---|---|
| `execution.checkpoint.created` | 步数/预算耗尽前保存检查点 | task_id, checkpoint_id, reason |
| `execution.paused_budget` | Task 进入 paused_budget | task_id, reason, checkpoint_id |
| `execution.recovering` | 恢复中（新 Worker 重建） | task_id, checkpoint_id |
| `execution.resumed` | Task 恢复 running | task_id, resume_reason |
| `budget.warning` | 用量 ≥80% 硬上限 | task_id, dimension, used, cap |
| `budget.exhausted` | 用量 ≥100% | task_id, dimension |
| `budget.grant_approved` / `grant_rejected` | 人工/控制器审批 | task_id, request_id, decision |
| `progress.updated` / `.stalled` / `.advanced` | ProgressEvaluator 状态变化 | task_id, status, evidence |
| `guard.loop_detected` / `guard.tool_blocked` | Guard 拦截 | session_id, turn_id, kind, count |
| `supervisor.budget_request.created` | Supervisor 提交申请 | task_id, request_id, evidence_refs |

断线重连：WS 退避重连 → 首帧 hello → 按 `seq` 补拉
`GET /api/sessions/{id}/events?kind=<kind>&limit=`（REST 回放）。
首次连接状态快照：`GET /api/tasks/{id}/execution-control`。

## 二、REST 契约（详见 api/openapi/execution-control.yaml）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/tasks/{id}/budget` | 预算账户 DTO（单位/已用/预留/可用） |
| GET | `/api/tasks/{id}/execution-control` | 控制状态 + 最新检查点 + resumable |
| GET | `/api/tasks/{id}/checkpoints` | 检查点列表（不泄内部快照） |
| POST | `/api/tasks/{id}/budget-requests` | Supervisor 申请（带证据） |
| GET | `/api/tasks/{id}/budget-requests` | 申请历史 |
| POST | `/api/tasks/{id}/budget-requests/{rid}/approve` | 人工批准（与自动申请分权） |
| POST | `/api/tasks/{id}/budget-requests/{rid}/reject` | 人工拒绝 |
| POST | `/api/tasks/{id}/resume` | 幂等恢复（原 Task ID 不变，新 Worker） |
| GET | `/api/harness/execution-control/policy` | 策略快照（enabled/thresholds/hard_limits） |

错误统一 `{"detail": "..."}`；校验失败 422；认证 Bearer（WS 同 token 走 query/头）。

## 三、状态枚举（稳定，不可随内部重构变化）

- 预算：`healthy | warning(≥80%) | exhausted(≥100%)`
- 进展：`advancing | stalled | blocked | regressing | unknown`
- 控制：`control_status: paused_budget | paused_review | running | null`（**独立**于 Task.status，前端不得用 Task.status 猜暂停原因）
- 决策：`allow|warn|review|approve|partial_approve|reject|checkpoint_pause|deny`
- 检查点恢复：`pending|restoring|restored|failed`

## 四、Mock 数据（前端开发用；单位见各 dimension.unit）

```json
// 正常运行
{"task_id":"task_ok","budget_status":"healthy","policy_version":1,
 "dimensions":{"tool_calls":{"unit":"count","hard_cap":200,"consumed":12,"reserved":3,"available":185}},
 "initial_grant":{"tool_calls":200},"extension_grant":{},"hard_cap":{"tool_calls":200}}

// 预算预警
{"task_id":"task_warn","budget_status":"warning","dimensions":{"tool_calls":{"unit":"count","hard_cap":200,"consumed":170,"reserved":10,"available":20}}}

// Supervisor 审查 → 申请获批
{"progress":{"task_id":"task_g","status":"stalled","reason":"工具调用 40 次但无工作区变化",
 "evidence":{"tool_calls":40,"tool_success":38,"test_failures":0,"test_passes":5,"workspace_changed":false}},
 "grant":{"id":"hbg_1","task_id":"task_g","requested_budget":{"tool_calls":100},
  "approved_budget":{"tool_calls":100},"decision":"approve","reason":"证据充分","evidence_refs":["tool_calls:40"]},
 "decision":{"decision":"approve","reason":"申请在硬上限内且证据充分","evidence_refs":["tool_calls:40"]}}

// 申请被拒（超硬上限）
{"decision":{"decision":"deny","reason":"维度 tool_calls 突破硬上限（190+100 > 200）","evidence_refs":["tool_calls:40"]}}

// 预算耗尽 → 检查点 → 暂停
{"task_id":"task_ex","execution_status":"paused","control_status":"paused_budget",
 "pause_reason":"已执行 41 步，超过步数上限 40，已保存检查点并暂停任务",
 "latest_checkpoint_id":"hcp_9","supervisor_status":"available","resumable":true,
 "checkpoint":{"checkpoint_id":"hcp_9","task_id":"task_ex","created_at":"2026-12-02T10:00:00Z",
  "reason":"step_limit","restorable":true,"checksum":"sha256:...","policy_version":1,"recovery_status":"pending"}}

// 恢复中 → 恢复完成
{"task_id":"task_ex","execution_status":"running","control_status":null,"resumable":false}

// 任务失败（硬拦截：loop_blocked）
{"kind":"guard.loop_detected","data":{"session_id":"s1","turn_id":"t1","count":6,"reason":"连续 6 轮无进展"}}
```

## 五、接入要点

1. 订阅 `execution.*` / `budget.*` / `progress.*` / `guard.*` / `supervisor.*` 事件实时刷新。
2. 预算页只消费 `/budget` DTO；**禁止前端自行推算余额**。
3. 暂停原因读 `control_status` + `pause_reason`，**不猜 Task.status**。
4. 恢复按钮调 `/resume`（幂等防重复点击）；批准后预算页刷新 `/budget`。
5. TypeScript 类型：`shared/contracts/execution-control.ts`（与 OpenAPI 一致）。
