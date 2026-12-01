# 群组"人工触发 + 自动接力 + 持续循环 + 可干预"落地计划

- 日期：2026-12-02
- 目标形态：用户下达一次任务 → A→B→C→D 自动接力 → 末位验收 → 未通过带反馈循环下一轮 → 通过则终止；全程可插话 / @指定 / 暂停 / 恢复 / 停止。
- 现状基线：`runtime/group_ops.py`（738 行）+ Migration 13/14 的 `agent_groups` / `group_members` + `DurableMessageBus`。**不新建 Runtime，不重写 Turn 状态机。**

## 1. 五项要求的现状对照

| 要求 | 现状 | 证据 | 判定 |
|---|---|---|---|
| 人工触发一次 | `start_group` + `send_group_message` | `group_ops.py:743`、`:477` | ✅ 已有 |
| 完成触发接力 | 只有 `completed` 才接力，其它终态一律不接 | `group_ops.py:608-612` | ✅ 已有 |
| 循环（末位→首位） | `_next_speaker` 取模回绕 | `group_ops.py:708-721` | ✅ 机制在，但无"轮次"概念 |
| 不限轮次 | `max_rounds == 0` 即不限 | `entities.py:383`、`group_ops.py:631` | ✅ 已有 |
| 暂停≠取消 | `pause_group` 只关 auto_relay，`stop_group` 才取消 | `group_ops.py:763-792` | ✅ 已有 |
| 去重 | `(group_id, turn_id)` 集合 + `client_message_id` | `group_ops.py:616-624`、`:521` | ✅ 已有 |
| **末位验收通过即终止** | 没有验收信号，只有 `max_rounds` / 单发言者两条终止路径 | `group_ops.py:627-633`、`:725` | ❌ 缺 |
| **"第 N 轮"与验收反馈** | 无 round 字段，接力文案里没有轮次、没有上一轮驳回理由 | `entities.py:374-406`、`:695-706` | ❌ 缺 |
| **插话不破坏执行链** | 插话被塞进发送者自己的队列（`enqueue_user`），并同时投递给下一目标 → 若别的成员正在跑，会并行开出第二条支路 | `group_ops.py:536-556` | ⚠️ 有风险，需改 |
| **@指定 Agent 后恢复原序** | mentions 只是改投递目标，不记录"原链位置"，插话处理后无从恢复 | `group_ops.py:498-504` | ❌ 缺 |
| **断点恢复** | 重启后 `scan_pending` 只看 deliveries/inbox；active 群组若无 pending 投递就静默停摆 | `manager.py:120-142` | ❌ 缺 |
| **异常重试** | failed 不接力（这条对），但没有重试计数与上限策略 | `group_ops.py:608` | ❌ 缺 |

## 2. 设计（最小改动）

### 2.1 轮次（round）

- `agent_groups` 增列 `round_no INTEGER DEFAULT 0`（Migration 15）；每次从末位回到首位时 +1。
- 每轮开始往群组时间线写一条 `sender_type=system`、`metadata={"kind":"round_start","round":N}` 的消息，前端据此画出"第 N 轮"分隔。
- 接力文案（`_relay_context_header`）补两行：`当前轮次：第 N 轮`、`上一轮验收结论：<reason>`。

### 2.2 验收（verdict）——需要你拍板的一点

三种可选，推荐第 1 种：

1. **专用工具 `report_verdict(accepted: bool, reason: str)`**：只在末位成员（`speak_order` 最大或 `role=reviewer`）的工具集里注册，调用后写 `tool_calls` 表 + `group.verdict`，`_advance_group_relay` 读到 `accepted=true` 就 `_finish_group(reason="accepted")`。结构化、留痕、不可用自然语言糊过去。
2. 末位 Agent 输出固定 JSON 块，运行时解析。实现最快，但模型可能不遵守格式，需要兜底。
3. 人工点"通过"。最稳，但破坏"无人值守"。

### 2.3 插话（interjection）

- 新表 `group_interjections`（group_id, message_id, mention_session_ids, mode[safe|interrupt], status[pending|handled], created_at）。
- `send_group_message` 不再把用户文本塞进发送者自己的 worker；改为：写时间线 → 若当前无运行中轮次，立即投递给目标；若有，入 interjection 表。
- 在 `_advance_group_relay` 的入口增加一次检查：**当前轮次是"这一棒的最后一次发言"时，先处理 pending 插话**（把它作为该成员的补充输入追加，而不是新开一条链），再决定接力目标；处理完从"原链位置"继续，而不是从插话者重新开始。
- `mode=interrupt` 才调用 `stop_current()` 打断当前轮次；默认 `safe`。

### 2.4 断点恢复

- `RuntimeManager.start()` 末尾加 `recover_active_groups()`：对 `status=active and auto_relay=1` 的群组，若无 pending delivery 且无 running turn，则按 `(group_id, round_no)` 幂等键重新投递给 `_next_speaker`；幂等键写进 deliveries 的 `causation_id`，重复不会双发。
- 已有 `mark_interrupted()` 会把挂起 turn 标成 interrupted，接力逻辑本身不会接 interrupted，所以恢复必须由这一处显式重建，不能依赖事件重放。

### 2.5 异常重试

- `agent_groups` 增列 `retry_limit INTEGER DEFAULT 1`；`_advance_group_relay` 在 turn 为 `failed` 时不接力，但若 `retry_count < retry_limit` 则重投给**同一发言人**（同一 group+turn 幂等键），并 emit `group.retry`。超过上限则 `_finish_group(reason="retry_exhausted")`。

## 3. 分阶段落地（每阶段独立可验收）

| 阶段 | 内容 | 触碰文件 | 验收方式 |
|---|---|---|---|
| G1 | round_no + 轮次消息 + 接力文案带轮次/反馈 | `entities.py`、`storage/migrations.py`、`group_ops.py` | 单测 + 真实三 Agent 跑两轮，群组时间线出现"第 1/2 轮" |
| G2 | `report_verdict` 工具 + 通过即终止 | `tools/registry.py`、`group_ops.py` | 真实 API：末位判通过 → 群组 ended，reason=accepted |
| G3 | 插话队列 + 安全边界 + 恢复原链 | 新表 + `group_ops.py` | 接力跑到一半插话，链不分支，插话后从原位置继续 |
| G4 | 断点恢复 + 重试上限 | `manager.py`、`group_ops.py` | 强杀进程后重启，群组自动续跑 |
| G5 | 前端：轮次分隔、插话面板、验收状态 | `frontend/lib/ui/pages/groups_page.dart` | 真机截图 + 真实 API 触发 |

## 4. 风险

- **Migration 15 会动真实库**（当前 Migration 14）。落地前必须备份 `%LOCALAPPDATA%\AgentWorkbench`，并在独立数据目录跑全量 pytest。
- G3 是本方案唯一会改"消息所有权"的地方（用户消息不再进成员会话），改完要重跑 `R3-MSG-B5` 那条联合验收。
- 验收工具只挂末位成员，不能挂全员，否则中间成员误判会提前结束整组。

## 5. 落地结果（2026-12-02 实现回写）

G1-G5 已全部落地，与本计划最初口径的差异如下（以代码为准）：

- **轮次与终态分离**：`group.round_completed`（回绕自增，任务未完成）与 `group.task_completed`（验收通过/停止/失败，整组终止）是两个事件，均已登记到 `events/catalog.py`。
- **验收 = 专用工具**：末位成员的 `report_verdict(accepted, reason)` → `record_group_verdict` 写 `agent_groups.verdict/verdict_reason`，accepted 立即 `_finish_group("accepted")` 并停止派活；非末位提交返回 denied 且带 `expected_session_id`。
- **插话排队**：新表 `group_interjections`；`POST /groups/{id}/messages` 增 `mode`，运行中默认 `safe` 入队返回 `queued_interjection`，`mode=interrupt` 才打断当前 turn。出队时机在每个 turn 边界，拼进下一棒上下文。
- **@ 临时插入**：投递写 `causation_id="mention:<group_id>:<resume>"`，该 turn 完成即回原 `step_idx`，不推进轮次。
- **重试**：`retry_limit/retry_count` + 指数退避（`RETRY_BACKOFF_BASE_S=2.0`，上限 30s），退避期间收到停止/暂停则放弃；成功轮次清零计数；耗尽转 `stop(reason=retry_exhausted)`。
- **启动恢复**：`RuntimeManager.start()` 调 `recover_active_groups()`，只扫 `status=active` 且 `auto_relay=1` 的群组，重复调用幂等。
- **前端**：群组页新增轮次/验收徽标与驳回原因、`round/verdict/retry` 分隔条、插话模式开关、排队提示条；系统消息只渲染成分隔条，不再重复成气泡。

验收证据（截至本次回写）：

- 后端 `tests/test_group_relay.py`（19 例）+ `tests/test_group_r3a.py` → 26 passed。
- 前端 `flutter analyze` 0 issue；`flutter test` 107 passed（其中群组 widget 10 例）。
- 真实 Release 渲染：`artifacts/acceptance/groups/ui-group-detail-20261202-044213/page5.png`（演示库，仅证明渲染与结构，不作为功能验收依据）。
- 真实模型端到端脚本 `scripts/acceptance_group_verdict_e2e.py` 已写好但**尚未执行**，accepted 全链路目前证据为单测级。
