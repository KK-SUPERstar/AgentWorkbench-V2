# R4 变更清单（监督复核用）

范围：会话中心 UI 命名、订阅创建/暂停恢复、历史补读、人工核验路径、R3 遗留拓扑项。

## R4-1 会话中心命名

文件：`src/agent_workbench/ui/main_window_v2.py`
- 侧栏数量变量 `agent_count` 改为 `session_count`，显示的是 `len(sessions)`，不再用 Agent 语义
  命名会话计数。
- 侧栏标题仍为“会话”，主入口“新建会话”，Agent 只出现在“配置库/Agent 配置库”。

## R4-2 订阅创建后的选中态保持

文件：`src/agent_workbench/ui/subscription_dialog.py` `_refresh()` 约 130-155 行
- 刷新前记录当前订阅 id，重建列表后恢复选中；没有选中时默认选第一条。
- 修复“暂停/恢复一次后选中丢失，第二次点击无对象”的 UI 路径问题。
- 验证：`ui_session_centric_smoke.py` 连续 `_toggle()` 两次，订阅 enabled 从 true→false→true。

## R4-3 订阅创建、Wake 授权、历史补读、人工核验冒烟

脚本：`artifacts/acceptance/session_centric/ui_session_centric_smoke.py`
- `SubscriptionDialog`：真实会话 A→B 有向边；未授权 Wake 先断言被拒绝（`显式授权`）；
  勾选授权后从 UI 创建 Wake 订阅，断言 `has_wake_grant` 为真。
- 历史补读：先向事件日志写入 2 条 A 的 `session_status`，订阅选择“补读全部历史”，
  创建后 `subscription_inbox("s_b") == 2`，cursor 为 0。
- 暂停/恢复：连续 toggle 两次，enabled 状态正确往返。
- `RecoveryDialog`：创建 running turn 后 `mark_interrupted()` 生成 pending 核验；对话框
  `turns.rowCount()==1`，选中后 `_resolve_turn("confirmed_done")`，pending 清空、turn 变
  `completed`。
- 输出：`WAKE_GUARD_OK` / `SUBSCRIBE_UI_OK ... cursor 0` / `SUBSCRIBE_PAUSE_RESUME_OK` /
  `RECOVERY_UI_OK` / `SESSION_CENTRIC_UI_OK`。

## R4-4 R3 遗留拓扑项

文件：`src/agent_workbench/ui/topology_v2.py`
- 无显式有向边的多成员协作不再伪造 initiator→partner 单边；只有成员数恰好为 2 时才回退。
- `AgentNode` 增加 `collab_count` 徽标（绘制在 route 标签右侧），`TopologyView.build()` 按
  会话去重统计参与的协作数；A 参与 2 个协作时显示“协作 2”。
- 平行边 lane 间距从 18px 调整为 22px，降低 3 条以上协作时的视觉重叠。
- `topology_smoke.py` 增加 3 成员、无显式边协作：仍为 3 会话/4 有向边，该协作不产生伪边；
  A/B/C 的协作徽标计数分别为 2/1/1。

## R4-5 多协作回复投递断言

文件：`tests/test_multi_collaboration.py`
- 回复 delivery 追加断言：`collaboration_id == first.id`、`task_id == first.task_id`、
  `trace_id == "trace_one"`、`source_turn_id == "turn_reply"`，验证回复不串到第二个协作。

## 测试

- 全量：`108 passed in 42.58s`；compileall 通过。
- `tests/test_multi_collaboration.py`：`4 passed`。
- UI 冒烟：`artifacts/acceptance/session_centric/ui_session_centric_smoke.py` 全部通过。
- 边界：offscreen 冒烟不等于真实桌面鼠标/键盘交互；真实桌面多窗口、托盘、拖动连线留 R5。
