# 群组自动接力：监督缺陷的修复记录

- 日期：2026-12-02
- 对应审查：`docs/audit/GROUP-AUTORUN-REVIEW.md`（独立监督者，只读）
- 范围：审查报告里的阻塞项 P0-1、P1-1 ~ P1-7；P2 明确留待后续

## 1. 修复清单

| 编号 | 问题 | 修法 | 回归用例 |
|---|---|---|---|
| P0-1 | 人工消息给发送者会话也开 `trigger=user` 轮次，被判成接力的"一棒"，导致多派首棒 + 用户回复被写成群组 agent 气泡 | `_advance_group_relay` 对 `turn.trigger=="user"` 和成员 `role=="user"` 直接返回；`send_group_message` 对 `role=user` 的发送者不再 `enqueue_user` | `test_user_mirror_turn_does_not_double_dispatch` |
| P1-1 | accepted 之后协作与任务仍是 `running`，排队投递仍在跑 | `_finish_accepted` 调 `stop_collaboration(collab_id, "群组验收通过")`：协作 `ended`、任务 `cancelled(finished)`、`cancel_for_collaboration` 清队列 | `test_accepted_closes_collaboration_and_task` |
| P1-2 | 前端只认 `kind=='group'`，`group.task_completed` / `group.round_completed` 到了也不刷新，徽标停在"待验收" | `app_store` 改为 `kind=='group' || kind.startsWith('group.')` | `group.task_completed 事件也要驱动刷新` |
| P1-3 | 运行中 safe 模式 @ 某人，`mention_session_ids` 落库后无人消费，@ 目标永远不发言 | `_drain_interjections` 返回 `(文本, items)`；新增 `_interjection_mentions`；主投递成功后被 @ 者补一条 `causation=mention:<gid>:<target>` 的投递（发信人 `system`，避免自投递被唯一键吞） | `test_interjection_mention_target_gets_a_turn` |
| P1-4 | 插话"先标记 handled、后投递"，入队失败即静默丢失 | 标记动作移到 `bus.enqueue` 成功之后（`_mark_interjections_handled`）；失败则留在 `pending` 等下一个边界 | 同 P1-3 用例的后半段断言 |
| P1-5 | 恢复固定从首棒重跑，无持久化幂等标记，`uncertain` 投递不计 pending 会重复投棒 | 有 queued/claimed 投递时只 `wake_delivery()`；否则按 `turns.last_completed_speaker()` 定位下一棒；causation 带 target 并用 `deliveries.exists_causation()` 做幂等 | `test_recover_resumes_after_last_speaker_and_is_idempotent` |
| P1-6 | `max_rounds`（轮）与 `delivery_count`（跳）量纲混用，3 人组两跳即被判超限 | 改为比较 `round_no`；`max_rounds=1` = 全员各说一次 | `test_max_rounds_and_single_speaker`（按新语义重写） |
| P1-7 | `pause`/`resume` 无终态守卫，可把已停止群组复活 | 两者对 `ended/stopped/archived` 抛 `ValueError` | `test_pause_and_resume_denied_on_terminal_group` |

另外顺手修的两个问题：

- 新增的 `group.round_completed` / `group.task_completed` 未登记到事件目录，全量测试的边界门禁会失败 → 已在 `events/catalog.py` 补登记（`task_completed` 不设 `critical`，因为 H1 的持久化集合是冻结的 16 个控制面事件）。
- 恢复用的两处原始 SQL 写在了 runtime 层，被 `check_boundaries.py` 判为越界 → 下沉为 `TurnRepository.last_completed_speaker()` 与 `DeliveryRepository.exists_causation()`。

## 2. 证据

| 项 | 结果 |
|---|---|
| `pytest tests/test_group_relay.py tests/test_group_r3a.py` | 34 passed |
| `pytest -q`（全量） | 见 `.tmp-pytest-full5.log`；修复前是 479 passed / 3 failed（全是门禁：新增事件未登记 + 新 SQL 越界），两处已修 |
| `flutter analyze --no-fatal-infos` | No issues found |
| `flutter test test/group_chat_test.dart` | 11 passed |
| 边界门禁 `scripts/check_boundaries.py --json` | `new_sql: []`、`unknown_events: []`、`violations: 0` |
| Release 真实启动 | `artifacts/acceptance/groups/ui-group-detail-20261202-051833/page5.png`（1424×861，159KB） |

**证据等级说明**：截图来自 `scripts/seed_group_demo.py` 播种的合成演示库，只能证明群组详情页在这套代码下能真实渲染出轮次条、验收徽标、驳回原因、插话排队提示和 round/verdict/retry 三种分隔条，**不能**当作功能验收证据。真实模型下的 accepted 终止、真崩溃恢复仍未验证。

## 3. 未修（P2，需单独排期）

- **P2-2** safe 模式在"无在跑 turn 且无 pending 投递"的空窗（如重试退避 sleep 中）仍可能和稍后醒来的重试投递并行。当前保留"用户消息优先"语义，只在 `mode=interrupt` 且无在跑 turn 时降级为排队。
- **P2-3** 退避 sleep 不可取消，`stop/pause` 只能等它醒来后放弃投递。
- **P2-4** 群组消息列表没有按 id 去重与稳定排序（前后端都靠"全量替换"兜底）。
- **P2-5** 前端 `sendGroupMessage` 未传 `client_message_id`，网络重试会产生重复消息/插话。
- **P2-6** `groups.update` 整行覆写，无版本号；当前单事件循环下不易交错，但挪线程就会丢更新。
- **P2-7** `report_verdict` 注册给了所有成员，只靠运行时 denied 拦截。
- **P2-8** Migration 15 的 DDL 与版本记录非原子。
- **P2-9** 验收分隔条靠中文前缀猜语气，应改用结构化 `verdict` 字段。
