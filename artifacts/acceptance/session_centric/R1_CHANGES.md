# R1 变更清单（监督复核用）

基线说明：R1 编辑在 R0 裁决异步到达前已开始，因此不存在严格 pre-R1 工作树。
当前受保护快照：`.snapshots/session-centric-r1-20261130-094059/working-tree.zip` 与
`working-tree.patch`。本清单用于从该快照中区分 R1 改动；R2/R3 改动不在此列。

## R1-1 claim_pending 冷协作饥饿

文件：`src/agent_workbench/storage/subscriptions.py`
位置：`claim_pending()`，约 442-461 行
改动：
- 删除“先取全局前 N 条、再在 Python 里过滤 collaboration_id”的逻辑。
- 改为 SQL 先按 `session_id/status='queued'/payload.collaboration_id` 过滤，再 `ORDER BY event_seq LIMIT ?`。
- 使用 `json_extract` + `json_valid`，空 collaboration 归入“无协作”桶。
- 结果：冷协作事件不会被其他协作的前 N 条挡住。

验证：`test_claim_pending_filters_before_limit_prevents_cold_collaboration_starvation`
（`tests/test_session_subscriptions.py` 约 440 行）构造 60 条 collab2 事件后插入 1 条 collab1，
claim collab1 limit=1 必须命中 collab1。

## R1-2 blocked 订阅重复写事件

文件：`src/agent_workbench/runtime/subscriptions.py`
位置：`_wake_authorized()` 约 122 行；`_block()` / `_mark_blocked()` / `_emit_blocked()` 约 361-391 行
改动：
- 四路径 Wake 授权检查统一走 `_mark_blocked`。
- 只有 `status != blocked` 或 `status_reason` 变化时才 `set_status` 与 emit `subscription_blocked`。
- 同一 inbox item 仍会单独标 `blocked`，但不重复产生同原因订阅阻断事件。

验证：`test_blocked_reason_is_journaled_once_during_backfill`
（约 472 行）对无 grant 的 wake 订阅补读 3 条事件，`session_events` 中
`subscription_blocked` 只能有 1 条。

## R1-3 DATA-MODEL / ADR 连接状态词表

文件：`docs/DATA-MODEL-SESSION-CENTRIC.md` 约 129 行；`docs/ADR-SESSION-CENTRIC.md` 约 57 行
改动：统一为
`unknown / connecting / reconnecting / connected / disconnected / auth_expired / auth_missing`。
该条只统一文档词表；运行时的 API/Codex/Web 映射属于 R2。

## R1-4 unarchive 订阅恢复语义

文件：`src/agent_workbench/storage/subscriptions.py`
位置：`disable_for_session()` 约 276 行；`restore_for_session()` 约 296 行
文件：`src/agent_workbench/application/service.py`
位置：`unarchive_session()` 约 491 行
改动：
- 归档只把 `status='watching'` 的订阅改为 `paused/session_archived` 并 `enabled=0`；
  手动 paused 与 blocked 保持原状态。
- 取消归档默认不自动恢复监听；显式 `restore_subscriptions=True` 才把
  `session_archived` 的订阅恢复为 watching，手动暂停不会恢复。
- blocked 订阅在归档时仅 `enabled=0`，不丢 status_reason。

验证：`test_archive_pauses_only_watching_and_restore_does_not_resume_manual_pause`
（约 499 行）。

## 不属于 R1（已划入 R2/R3）

- `session_wake_ledger` 24h 清理、`record_wake`、`count_recent_wakes`、cooldown/rate-limit 持久化：R2。
- `runtime/events.py` 关键事件 journal 失败抑制分发：R2。
- `ui/topology_v2.py` 同会话多协作平行边：R3。
- `runtime/session_worker.py` 登录/授权错误词映射、`ui/main_window_v2.py` reconnecting 文案：R2。

## 测试

R1 新增 3 个测试后，`tests/test_session_subscriptions.py` 由 16 项变为 19 项；
新增 R2 测试后当前为 23 项。R1 验收只取上述 3 个测试，不把 wake ledger 清理算入 R1。
