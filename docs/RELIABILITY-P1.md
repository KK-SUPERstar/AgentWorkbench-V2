# 可靠性补强 P1 验收（外部副作用幂等、Task 预算、Task 聚合）

时间：2026-11-30
分支：`main`
基线：`cd501e5`
范围：只推进执行可靠性与 Task 管理；不启动 Supervisor，不创建子 Agent，不拆分进程，不引入中心服务；保留现有 Runtime、Adapter、Message Bus 和拓扑。

## 一、结论

本轮把“记录外部副作用”推进到“执行前查询稳定幂等键，并在策略允许时复用结果”。同时补齐 Task 预算强制执行、预算超限暂停/人工确认恢复、多 Agent Task 聚合和 Task 重启恢复提示。

必须明确：**没有实现“所有外部副作用绝对幂等”**。当前只对本地可证明的文件写入和只读命令提供缓存复用；非只读命令、未知外部 API 写入仍只能进入 `uncertain` 并等待人工核验。HTTP/API 工具当前不存在，`server_idempotent` 只是预留策略分支。

| 项目 | 结果 | 证据 |
|---|---|---|
| `write_file` 同 Task 重复写入复用 | 通过 | `artifacts/acceptance/p1_idempotency.json` |
| 非幂等命令执行后强杀、重启后不盲目重放 | 通过 | `artifacts/acceptance/p1_idempotency_kill.json` |
| `uncertain` 阻塞重复调用、人工 accept 后可复用 | 通过 | 同上 |
| Task 预算（模型调用）暂停、拒绝非强制恢复、人工 override 后继续 | 通过 | `artifacts/acceptance/p1_budget.json` |
| Token / 工具调用 / 墙钟预算触发 | 通过 | `artifacts/acceptance/p1_budget_limits.json` |
| Task、Agent、Turn、Delivery 关联 UI | 通过 | `artifacts/acceptance/p1_ui.json` |
| Migration 5（真实库 + 有数据 v4 副本） | 通过 | `artifacts/acceptance/migration5.json` |
| 旧强杀恢复回归 | 通过 | `artifacts/acceptance/p0_kill.json` |

## 二、外部副作用幂等的保证边界

### 2.1 幂等键

稳定键格式：

```text
v2:<scope>:<tool_name>:<sha256(canonical_args)>
```

- `scope`：
  - `write_file`：`task:<task_id>`（无 Task 时 `session:<session_id>`），使同一 Task 内相同路径和内容可跨 Delivery 合并；
  - `apply_patch`、`run_command`：优先 `delivery:<delivery_id>`，无 Delivery 时 `turn:<turn_id>`。
- 键中不包含模型生成的 `call_id`。`call_id` 每次重试都会变化，不能作为稳定身份。
- `retry_safe` 是模型可见的建议参数，不改变命令实际执行语义，因此在规范化参数时移除；否则适配器事件与工具函数默认值不一致会生成两个键。
- 参数 canonical JSON 排序后再哈希。

### 2.2 策略与真实保证

| 工具/操作 | 策略 | 可自动复用？ | 真实保证边界 |
|---|---|---|---|
| `write_file` | `local_cache` | 是 | 同一 Task/会话、同一路径和内容；文件系统写入可重复执行且结果一致 |
| `apply_patch` | `local_cache` | 是 | 同一补丁内容；依赖目标文件当前状态，跨 Task 不自动复用 |
| `run_command` 只读白名单 | `local_cache` | 是 | `git status/diff/log/show`、目录列举、读取、`echo/pwd/whoami/Test-Path` 等；只保证读取结果可复用，不保证命令没有隐性副作用 |
| `run_command` 其他命令 | `uncertain_only` | 否 | 即使已有成功记录，也不自动复用；重复请求直接阻塞 |
| `http_request` 带 `idempotency_key` | `server_idempotent` | 设计上可复用 | **当前没有 HTTP 工具，未实现真实 API 写入**；服务端是否真正幂等取决于供应商 |
| 其他未知工具 | `uncertain_only` | 否 | 没有保证 |

`uncertain_only` 的语义是“不能证明可以安全重放”，不是“已经保证没有副作用”。对非只读命令，成功记录也不会被当成可复用缓存。

### 2.3 状态机与执行前决策

```text
reserve -> started
started -> succeeded | failed | denied | uncertain
uncertain -> accepted | discarded | requeued
requeued -> started（人工批准后重试）
```

`SideEffectManager.begin()`：

- `succeeded` + `local_cache/server_idempotent` → `reuse`，不执行工具；
- `succeeded` + `uncertain_only` → `block`，不盲目重放；
- `accepted` → `reuse`，使用人工确认结果；
- `started` + 当前调用 → 执行；
- `started` + 其他调用 → 阻塞；`write_file/apply_patch` 会短暂等待首个并行写入完成，再决定复用或阻塞；
- `uncertain/discarded/failed` → 阻塞，等待人工恢复；
- `requeued` → 重新打开为 `started` 后执行（仅人工 `force` 路径）。

### 2.4 真实强杀证据

`p1_idempotency_kill.json`：真实 DeepSeek 调用非只读 PowerShell 命令，命令先写入 `EXTERNAL-WRITE-ONCE`，随后保持运行。父进程在标记文件已出现、工具仍未返回时执行 `taskkill /F /T`。

重启后：

- Turn `turn_676c0687ff94bc97`：`interrupted`；
- Tool：`uncertain`；
- Effect `fx_30a502afe8e8a3d9`：`uncertain`，`policy=uncertain_only`，`attempt_count=1`；
- Delivery `dlv_p1_idem_kill`：`uncertain`，`notify_pending` 后仍为 `uncertain`；
- 同一幂等键再次 `begin`：`block`，原因“外部副作用状态为 uncertain，等待人工核验，不自动重放”；
- 工具调用数始终保持 1，标记文件始终只有一行；
- 人工 `accept` 后 delivery 完成、effect 转 `accepted`，同一键再次 `begin` 返回 `reuse`，不再执行命令。

这是本轮最重要的证据：**外部写入已经发生、本地未记录成功时，重启不会自动重放。**

### 2.5 文件缓存证据

`p1_idempotency.json`：真实模型在 Task `task_58e0a395134fb683` 内调用 `write_file` 两次，路径和内容完全相同：

- 2 次工具调用均 `success`；
- 只有 1 条 `external_effects`，`policy=local_cache`，`status=succeeded`；
- 第二次结果包含 `reused=true`；
- 文件内容为 `IDEM-CACHE-TASK-1`；
- Effect 保存的是第一次真实写入结果，第二次复用不会覆盖它。

## 三、Task 预算

### 3.1 预算键与语义

- `max_tokens`：所有真实 Turn 的 `input_tokens + output_tokens` 总和；
- `max_model_calls`：Turn usage 中的 `requests` 总和；
- `max_tool_calls`：Turn usage 中的工具调用数；
- `max_wall_seconds`：Task 开始到当前/结束的墙钟秒数；
- 上限为**包含端点的硬上限**：`observed >= limit` 即视为达到预算；
- `0` 是合法预算（表示不允许任何消耗）；本轮修复了此前把 0 当成未配置的问题；
- 预算检查在两处执行：
  1. `SessionWorker._process()` 创建 Turn 前：超限则不创建 Turn，Delivery 重新置 `queued`，会话暂停；
  2. `RuntimeManager.on_turn_completed()`：当前 Turn 完成后检查，超限则暂停 Task/协作，不取消刚完成的 Turn。

### 3.2 暂停与人工恢复

预算超限时写入：

- `tasks.progress.budget_blocked`：完整 BudgetReport；
- `budget_blocked_at`、`budget_block_reason`；
- `recovery_required=True`、`recovery_reason="budget_exceeded"`；
- `budget_events`：记录 kind、limit、observed、action=`paused`；
- 关联 running collaboration 暂停，Task 状态 `paused`。

`resume_task(task_id)` 非强制时，如果预算仍超限，抛出 `ValueError`，不会静默继续。人工确认后调用 `resume_task(..., force_budget=True)`：

- 写 `budget_override=True`、override 时间和备注；
- 清除 `recovery_required`；
- 恢复暂停的协作；
- 写 `budget_events` action=`manual_override`；
- 后续检查把 `overridden` 视为不阻塞。

### 3.3 真实验收

`p1_budget.json`：Task `task_060b50c810e57805`，`max_model_calls=1`。第一个真实 DeepSeek Turn 完成后：

- Task `paused`，`budget_blocked` 记录 `max_model_calls 1/1`；
- `budget_events` 有 `paused`；
- 非强制 `resume_task` 返回错误；
- `force_budget=True` 后 Task `running`，第二个 Agent 的 Delivery 完成；
- 最终 2 个 Turn、2 个 Delivery、3 个 Task 会话，`model_calls=2`，override 生效；
- 两个 Delivery 均 `completed`。

`p1_budget_limits.json`：

- `max_tokens=1`：真实 Turn `turn` 完成后暂停，`observed=1372`；
- `max_tool_calls=0`：Turn 数 0，Delivery 保持 `queued`，不调用模型；
- `max_wall_seconds=0`：Turn 数 0，Delivery 保持 `queued`，不调用模型。

## 四、Task / Agent / Turn / Delivery 聚合

- `TaskRepository.usage()` 汇总真实 Turn 的 token、模型调用、工具调用、Delivery 数和墙钟时间；
- `TaskRepository.turns()`、`DeliveryRepository.list_by_task()` 提供 Task 下的 Turn/Delivery 列表；
- `TaskManagerDialog` 改为 8 列：标题、状态、Agent、Turn、Delivery、预算用量、恢复、更新时间；
- 详情展示 Task ID、Agent 会话、Turn 列表、Delivery 列表、预算报告和预算阻断原因；
- `MainWindow` 状态栏显示“需人工恢复任务：N”，提示使用“恢复”/“任务”入口；
- 预算阻断时点击“恢复”会弹窗要求人工确认，确认后以 `force_budget=True` 继续。

`p1_ui.json`：Task `task_25bfa80b0938c7b0`，2 个 Agent、1 个 Turn、1 个 Delivery，8 列表头和行值正确，详情包含四个 ID，恢复提示可见。

## 五、Migration 5

新增：

- `external_effects.policy`（默认 `unknown`）；
- `external_effects.idempotency_scope`；
- `external_effects.attempt_count`（默认 1）；
- 索引 `idx_external_effects_key`、`idx_external_effects_task`；
- `budget_events(id, task_id, kind, limit_value, observed_value, action, note, created_at)`；
- 索引 `idx_budget_events_task`。

迁移记录（`migration5.json`）：

- 真实本地库迁移前备份：`.acceptance/workbench_pre_migration5.db`；
- 真实库 `schema_migrations` 4 → 5；
- 有数据的 v4 副本 `.acceptance/p0_kill/state/data/workbench.db` 复制后迁移：3 sessions、1 task、1 turn、2 deliveries、1 external_effect 全部保留，`schema_migrations` 4 → 5；
- 真实库当前没有业务行（sessions/tasks/turns 均为 0），迁移没有丢失数据；有数据兼容性由上述 v4 副本验证。

## 六、测试与代码

- `pytest -q`：**34 passed**（约 13s）；
- 新增测试：
  - `test_side_effect_pending_match_ignores_adapter_default`：适配器参数与工具默认参数不一致时仍只有一个幂等键；
  - `test_budget_zero_limit_is_enforced`：0 预算合法且立即阻塞；
  - `test_effect_finish_preserves_first_result_and_reopen_clears`：首次结果不被复用结果覆盖，人工重试清空旧结果；
- 新增验收脚本：
  - `scripts/acceptance_p1_idempotency_cache.py`
  - `scripts/acceptance_p1_idempotency.py`
  - `scripts/acceptance_p1_budget.py`
  - `scripts/acceptance_p1_budget_limits.py`
  - `scripts/acceptance_p1_ui.py`
  - `scripts/acceptance_migration5.py`

## 七、未完成与不能宣称的部分

- **没有 HTTP/API 工具**，所以没有真实“服务端幂等 API 写入”验收；`server_idempotent` 只是策略分支。
- 非只读 `run_command` 不能保证幂等；只能在 `uncertain` 时人工核验，不能自动查询外部状态。
- `write_file` 的复用边界是“同一 Task/会话 + 同一路径 + 同一内容”；如果外部进程在两次写入之间修改了文件，缓存不会检测。
- `apply_patch` 有代码接入和单测，但没有真实模型端到端证据；其缓存依赖补丁前文件状态，跨 Task 不自动复用。
- 幂等身份是“逻辑操作 scope”，不是全局命令字符串：相同命令在新 Delivery 中会被视为新操作；这不是全局去重。
- 预算墙钟在 Task 暂停瞬间可能显示 0～数秒的取整差异；预算事件记录的是评估时的观测值。
- 预算恢复弹窗只做了 offscreen Qt 验证，没有在真实桌面点击确认。
- Supervisor 继续冻结；P5 打包和 A01–A10 仍未开始。
