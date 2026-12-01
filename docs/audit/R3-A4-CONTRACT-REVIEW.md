# R3-A4 契约复核：群组控制器 ↔ Scheduler / EventBus / Hook

- 复核对象：`G:\AW-GROUP` `docs/ARCHITECTURE-V2.md` §5.2.1（提交 `accd226`）
- 复核人：B 线
- 方法：逐条断言回查实现代码，能对上的打勾，对不上的写明位置
- 结论：**7 条成立，1 条系统性不一致（群组终态没有落库）**

## 1. 逐条核对

| # | 契约断言 | 代码位置 | 结论 |
|---|---|---|---|
| 1 | 只有数据库 `completed` 轮次触发接力 | `group_ops.py:447-449` 读 `repo.turns.get(turn.id).status != COMPLETED` 直接 return | ✅ 成立 |
| 2 | 失败/取消/中断不接力 | 同上（内层兜底）+ `manager.py:252` 先过预算 | ✅ 成立 |
| 3 | 接力幂等键 `(group_id, turn_id)` 内存去重 | `group_ops.py:455-463` `_group_delivered_turns` 集合 | ✅ 成立 |
| 4 | 投递层幂等 `(collaboration_id, source_turn_id, recipient_session_id)` | `migrations.py:139` `UNIQUE(collaboration_id, source_turn_id, recipient_session_id)` | ✅ 成立 |
| 5 | `relay_skipped` 留痕、群组状态不变 | `group_ops.py:493-498` `emit("group", status="relay_skipped")` 后 return | ✅ 成立 |
| 6 | `group` 事件 critical、先落库再分发 | `events/catalog.py:126` `critical=True, owner="runtime/group_ops", recovery="source_of_truth"` | ✅ 成立 |
| 7 | 预算 blocked 不投递 | `manager.py:245-248` `check_task_budget().blocked` 直接 return | ✅ 成立 |
| 8 | `_next_speaker` 返回 None ⇒ **群组 ended** | `group_ops.py:466-471` 只设 `ended_reason` 并 emit `status="ended"`，**没有改 `group.status`** | ❌ 不一致 |

## 2. 不一致的具体形态

契约 §5.2.1 写「None = 无下一发言者（单发言者/全 user 群组），群组 ended」，但实现里三处「结束」都只改了附属字段、没改 `status`：

| 触发 | 位置 | 实际写入 |
|---|---|---|
| 单发言者无下一人 | `group_ops.py:467-470` | `ended_reason="single_speaker"`，emit `ended` |
| 达到 `max_rounds` | `group_ops.py:473-479` | `ended_reason="max_rounds"`，emit `ended` |
| 用户停止 | `group_ops.py:581-584` | `auto_relay=False`、`ended_reason=reason`，emit `stopped` |

三处都不改 `group.status`，所以 `status` 会永远停在 `active`。

## 3. 影响面（为什么这条必须修）

1. **UI 把「停止」显示成「暂停」**：`groups_page.dart:320` 用 `auto_relay` 判文案、`:444/:450` 用 `status` 判状态，两个字段语义分叉，同一次 stop 会同时出现「已暂停接力」和「进行中」。这是已发给 A 的 D2。
2. **按 status 过滤的地方全部失真**：`list_groups(status=...)`、归档判断、`group_progress` 的 `collaboration_status` 都会把已结束的群组当活跃。
3. **契约本身失去可核性**：文档说 ended，数据库说 active，后面接 Scheduler 时无从判断该不该再推进。

## 4. 建议修法

- 群组状态机补终态：`active` / `paused` / `stopped` / `ended`（`archived` 保留为独立标记，不与运行态混用）。
- 三处结束路径统一走一个 `_finish_group(group, reason)`：写 `status`、写 `ended_reason`、关闭 signal、emit 一次事件。不要三处各写一遍。
- `pause_group` 只写 `auto_relay=False` + `status="paused"`；`resume_group` 反向。
- UI 三态按 `status` 渲染，`auto_relay` 只用于「是否会自动推进」这一句描述，不再兼职状态。
- 加测试：三个结束路径各断言 `status` 落库值，并断言 `stop` 之后列表文案不含「已暂停」。

## 5. 复核边界

- 只核了契约里可落到代码的 8 条；Scheduler 策略注入、Task Planner 自动建群、Hook 接入三条契约自述「未实现」，本轮不判缺陷，但需在 R3 收口时保持同样标注。
- 未跑多轮真实接力验证这些断言；语义证据来自 A 的 `real-e2e.json`（17/17），我复核的是代码路径而非运行时。
