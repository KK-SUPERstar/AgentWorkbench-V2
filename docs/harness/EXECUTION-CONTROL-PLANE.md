# Execution Control Plane — 审计与实施方案（2026-12-02）

> 指令：`121.md`（Execution Control Plane 冻结决策：分级动态预算 / Supervisor 评估+申请 /
> 预算耗尽 → 检查点暂停）。本文是实施前盘点结论与分阶段方案，**不重复建设** Runtime、
> SessionWorker 或 Orchestrator。

## 一、现有执行链路（盘点结论）

```
用户消息 → AppService.send_message → DurableMessageBus 投递
  → SessionWorker._queue → _process(TurnRequest)
    → ExecutionPipeline.run_agent
       ├─ build_guard(turn)        每轮新建 ExecutionGuard（guard.py）
       ├─ create_adapter → adapter.send_message（模型循环）
       ├─ on_tool_call → guard.before_tool 拦截
       │    ├─ 放行 → tool_calls.start + 执行
       │    └─ 拒绝 → handle_guard_denied
       │         fatal kinds（step_limit/loop_blocked）→ host._guard_fatal
       │         → run_agent 末尾 raise GuardBlockedError → 轮次 FAILED ← 用户痛点
       ├─ on_tool_result → guard.note_tool_result + check_mid_turn_budget
       └─ 完成 → finish_completed + turn_finished(completed)
```

## 二、已有资产（必须复用，不重建）

| 资产 | 位置 | 状态 |
|---|---|---|
| Task 实体 + pause/resume/cancel | entities.py / service.py / tasks.py 路由 | ✅ 完整 |
| Task 预算评估 + 暂停 | `manager.check_task_budget`（budget_exceeded 事件） | ✅ |
| 预算上限追加/清除 | `resume_task_with/without_budget` | ✅ |
| 多维用量账本 | `harness_budget_usage`（Migration 11，token/请求/cost，cost 不伪造） | ✅ |
| Guard 指纹重复检测 | `guard.before_tool`（repeat/loop/step 三类） | ✅ |
| 检查点 | `harness_checkpoints`（Migration 11，session/turn/step/state_json） | ✅ 写入已有，**无暂停语义消费** |
| Guard 事件审计 | `harness_guard_events` | ✅ |
| 结构化错误 | `turn_errors`（Migration 12，含 guard_step_limit） | ✅ |
| 事件总线 + WS | EventBus（SQLite journal）+ EventHub（/events，token 鉴权，kinds 校验） | ✅ |
| 断线重连 | WS 退避 + seq/event_id 去重 + REST 事件回放 | ✅ |

## 三、缺口（本次要建）

1. **步数上限语义错误**（核心痛点）：`step_limit` 现在直接判轮次 FAILED。
   冻结决策要求：→ 检查点保存 → Task 进入 `paused_budget` → 审批后**新 Worker** 续跑。
2. **预算账户账本缺失**：有用量流水无账户（reserved/consumed/hard_cap/原子预留）。
3. **无 ProgressEvaluator**：进展评估（git diff/测试结果证据）。
4. **无 Supervisor 接入**：预算申请/证据/审批链。
5. **无 PolicyDecisionEngine**：统一决策（allow/warn/review/approve/...）。
6. **无执行控制状态机**：running/warning/evaluating/checkpointing/paused_budget/...
7. **无 Finalization Lane**：第 41 步清理临时文件被拦的受限收尾通道。
8. **无执行控制 API 契约**：policy / execution-summary / execution-control /
   budget-requests / checkpoints 读取 / resume(checkpoint_id)。

## 四、目标模块（挂在现有 Runtime 之上）

- `ExecutionControlPlane`：决策汇聚入口（不执行模型/工具）
- `BudgetManager`：账户账本 + 原子预留（复用 harness_budget_usage 流水）
- `ProgressEvaluator`：证据化进展（git diff/测试/工具结果）
- `SupervisorIntegration`：只评估+申请，不批不绕过
- `PolicyDecisionEngine`：统一审批（硬限制不可绕）
- `RecoveryController`：检查点 → 新 Worker 恢复（不用协程栈/内存对象）

## 五、数据库（Migration 16，增量）

- `harness_budget_accounts`：账户（scope_type/scope_id/parent/initial_grant/
  extension_grant/consumed/reserved/hard_cap/version，事务化扣减）
- `harness_budget_events`：消耗账本（dimension/amount/measurement_status/
  idempotency_key）
- `harness_budget_grants`：申请+审批（decision/reason/evidence_refs）
- `harness_checkpoints` 扩展：task_id/policy_version/checksum/reason
- `tasks.status` 增加控制状态（paused_budget 等，与既有 paused 区分：
  `progress.control_status` 独立字段，不破坏既有枚举）

## 六、前后端契约（第七/八节要求的 API）

既有等价接口优先扩展：`/tasks/{id}/budget`、`/tasks/{id}/budget-events`、
pause/resume/cancel 已在。新增：`execution-control/policy`（扩展现有
harness guard settings）、`agents/{id}/execution-summary`、
`tasks/{id}/execution-control`、`tasks/{id}/budget-requests`（Supervisor 申请 +
人工审批）、`tasks/{id}/checkpoints`（读取，不泄快照）、
`tasks/{id}/resume`（幂等，checkpoint_id）。事件走 EventBus 既有 kinds：
budget.warning / progress.* / guard.* / execution.* / supervisor.*。

## 七、分阶段实施（每阶段独立提交）

- **H1.1（已完成，本分支）**：Guard 决策式重构——step_limit 改为「检查点保存 +
  Task paused_budget」而非轮次失败（GuardDecision.fatal 软硬分离，loop_blocked 仍硬）；
  manager.pause_for_control（控制状态持久化 + execution.checkpoint.created /
  execution.paused_budget 事件）；resume_task 清控制状态 + execution.resumed；
  Finalization Lane（TaskService.finalize_task：工作区内 delete_paths 白名单 + 越界拒绝 +
  逐条审计，任意 run_command 不在白名单）；Migration 16（harness_checkpoints 扩展
  task_id/policy_version/reason/checksum；控制状态走 tasks.progress.control_status，
  不破坏既有枚举）。测试：tests/test_execution_control_h11.py 5/5；全量 523 passed；
  门禁 PASS（manager 500 行内）。
- H1.2：BudgetManager 账户账本 + ProgressEvaluator + 循环检测升级。
- H2：Supervisor 接入 + 预算申请 + PolicyDecisionEngine 审批。
- H3：动态策略 + Agent 预算协调。
- H4：API 契约文档 + OpenAPI + TypeScript DTO + Mock + 接入指南。

## 八、兼容性红线

- 不改 Task/Session/Turn 既有枚举（控制状态走 progress.control_status 新字段）
- 不破坏 Runtime/SessionWorker/群组接力
- WebSocket 事件新增 kind 必须登记 catalog（AST 测试强制）
- 前端零改动即可继续运行；新契约全部为增量
