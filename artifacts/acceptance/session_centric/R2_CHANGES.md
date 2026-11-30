# R2 变更清单（监督复核用）

范围：wake ledger 生命周期、cooldown/rate-limit 持久化、priority 排序、关键事件 journal 边界、
运行时连接状态映射、协作领取索引、去重 suppressed 语义。

## R2-1 wake ledger 24h 清理

文件：`src/agent_workbench/storage/subscriptions.py` `cleanup_wake_ledger()` 约 263 行
文件：`src/agent_workbench/runtime/subscriptions.py` `start()` 约 71 行、`_cleanup_loop()` 约 99 行
- 启动时同步清理一次；运行中每 6 小时清理一次；`stop()` 取消清理任务。
- 保留窗口默认 24h；只删 ledger，不删 inbox/事件日志。
- 验证：`test_wake_ledger_cleanup_and_recent_wake_count`（约 523 行）插入 1 条 2020 年旧行与 2 条近期行，清理后只剩 2 条。

## R2-2 cooldown / max_wakes 跨重启

文件：`src/agent_workbench/storage/subscriptions.py`
`record_wake()` 约 246 行、`count_recent_wakes()` 约 253 行
文件：`src/agent_workbench/runtime/subscriptions.py` `_can_wake()` 约 263 行、
`_flush_after()` 约 342 行
- 成功唤醒后写 `session_subscriptions.last_wake_at`，并写一条
  `session_events(kind='subscription', status='wake')` 作为唤醒批次审计。
- `_can_wake` 同时检查：进程内 monotonic 冷却、落库 `last_wake_at`、近 60s
  `subscription/wake` 事件批次数；统计的是批次，不是 inbox 事件数。
- 进程重启后 `_last_wake`/`_wake_windows` 为空，但落库数据仍能阻止冷却期/超频唤醒。
- 验证：`test_cooldown_uses_persisted_last_wake_at`、`test_wake_rate_limit_counts_batches_not_events`。

## R2-3 priority 排序

文件：`src/agent_workbench/storage/subscriptions.py` `pending_wake()` 364 行
- `ORDER BY s.priority DESC, i.created_at ASC`；同一 Session 多订阅时高优先级先被扫描。
- 验证：`test_pending_wake_orders_subscriptions_by_priority`（约 582 行）。

## R2-4 关键事件 journal 失败边界

文件：`src/agent_workbench/runtime/events.py` `emit()` 约 83-104 行
文件：`src/agent_workbench/storage/event_log.py` `accepts()` 约 108 行
- journal 仍先写后发；新增 `accepts(kind)` 判断关键事件。
- journal 写失败或关键事件返回 None 时，**不向监听者分发**，stderr 记录 diagnostic；非关键事件仍可分发。
- 验证：`test_critical_event_not_dispatched_when_journal_write_fails`（约 103 行）。
- 边界：这是 fail-closed，不是无限重试；数据库长期不可用时关键事件不会假发送，但调用方需从日志/恢复流程处理。

## R2-5 运行时连接状态映射

文件：`src/agent_workbench/adapters/base.py` `connection_state` 约 34 行
文件：`web_agent.py` 约 81 行、`codex_native.py` 约 235 行
文件：`src/agent_workbench/runtime/session_worker.py` 约 463 行、752 行
文件：`src/agent_workbench/ui/main_window_v2.py` 约 554 行
- Adapter 只根据真实 `_status`/错误文本映射：completed→connected，failed→disconnected，登录/401→auth_expired；未探测→unknown。
- SessionWorker 在异常路径读取 adapter.connection_state 并落库，再保留原有的 401/登录/Credential 兜底。
- UI 补 `reconnecting` 文案。
- 边界：Codex/Web 的真实断线重连事件仍取决于 Adapter 是否上报；本轮没有伪造 connected，也没有把“进程存在”当“已登录”。真实断线/重启验收留 R5。

## R2-6 协作领取索引与去重语义

文件：`src/agent_workbench/storage/subscriptions.py` `InboxRepository.__init__` 约 421 行
- 启动时 `CREATE INDEX IF NOT EXISTS idx_inbox_collab_event`，表达式列
  `COALESCE(json_extract(... collaboration_id), '')`；不改 schema 版本，兼容已迁移 v8 库。
- `_flush_after` 跨订阅重复事件改为 `status='suppressed', error='duplicate_wake'`，与 DATA-MODEL §8.3 对齐。
- 验证：`test_claim_pending_filters_before_limit...` 同时断言索引存在；`test_cross_subscription_wake_ledger_wakes_once` 仍通过。

## R2-7 B1：wake 门禁只在实际唤醒前调用一次

文件：`src/agent_workbench/runtime/subscriptions.py`
- `_on_event()` 与 `backfill()` 不再逐事件调用 `_can_wake()`，匹配事件一律进入批处理队列。
- `_queue_wake()` 约 293 行改为统一走 `_schedule_pending()` 约 298 行；同一订阅只保留一个
  `_flush_after` 任务，burst 事件在 batch window 内合并。
- `_flush_after()` 约 317 行在真正 claim/wake 之前只调用一次 `_can_wake()`（约 335 行）；
  被冷却/限流拒绝时，把整批 ID 放回 `_pending`，按 `_wake_retry_delay()` 约 384 行延迟重试，
  不再逐事件切碎批次。
- `max_events_per_wake` 截断后的剩余事件会重新入队并继续处理，不再丢失。
- 当前 `_can_wake` 全文件仅剩 `_flush_after` 一个调用点。
- 验证：新增 `test_cooldown_does_not_split_burst_into_multiple_wakes`（约 184 行）：默认
  `cooldown_s=10` 下连续 3 个 burst 事件只产生 1 次 wake，且该批包含 3 个 inbox item。

## 测试

- 全量：`108 passed in 42.19s`；compileall 通过。
- R2 定向：`5 passed, 20 deselected`（batch/cooldown burst/rate_limit/cross_subscription）。
- 未完成边界：外部 Codex/Web 真实断线重连、24h 清理的实际长时运行未做；只有启动清理、周期任务代码与单元测试。
