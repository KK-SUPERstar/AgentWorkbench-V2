# Delivery 状态机（STATE-MACHINE）

## 1. 状态定义

| 状态 | 含义 | 谁写入 |
|---|---|---|
| `queued` | 已入库，等待 Worker | MessageService / 重试 |
| `delivering` | Worker 已取出，正在交接给执行器 | SessionWorker.claim |
| `delivered` | 目标已接收（消息已进入 Session 上下文） | SessionWorker |
| `acknowledged` | 目标 Worker 明确确认接管 | SessionWorker |
| `processing` | Turn 已开始执行 | TurnLifecycle |
| `completed` | 对应 Turn 完成 | TurnLifecycle |
| `failed` | 投递或执行失败 | 任一处 |
| `cancelled` | 被明确取消（成员移除、停止、取消任务） | GroupOps / CollaborationOps |
| `retry` | 等待人工或自动重试 | MessageService |

## 2. 合法迁移

```
queued ──► delivering ──► delivered ──► acknowledged ──► processing ──► completed
   │            │             │              │               │
   │            └─────────────┴──────────────┴───────────────┴──► failed
   └──────────────────────────────────────────────────────────► cancelled
queued / failed / uncertain ──► retry ──► queued
```

- 终态：`completed`、`cancelled`。`failed` 可进入 `retry`。
- 禁止 `completed → *`、`cancelled → *`。
- 禁止 `queued → completed` 跳变（必须经过 `delivering`）。

## 3. 与现有实现的映射（一期不做改名，避免破坏既有测试）

现有 `deliveries.status` 取值为：`queued` / `claimed` / `running` / `completed` / `failed` / `uncertain` / `requeued`。

| 契约状态 | 一期落地值 | 说明 |
|---|---|---|
| queued | `queued` | 一致 |
| delivering | `claimed` | 语义等价，二期改名 |
| delivered | `claimed` | 目标接收点合并到 claim 之后 |
| acknowledged | `claimed` | 一期不细分 |
| processing | `running` | 语义等价 |
| completed | `completed` | 一致 |
| failed | `failed` / `uncertain` | uncertain 表示进程崩溃留下的不确定态 |
| cancelled | `cancelled` | 新增值，需在迁移中允许 |
| retry | `requeued` | 现有重排队 |

**对外展示**：`GET /messages/{id}/deliveries` 同时返回 `status`（原始值）与 `stage`（契约状态），前端只读 `stage`，不解析原始值。二期完成后 `status` 与 `stage` 合并。

## 4. 关键约束

1. **delivered ≠ completed**。`delivered` 只表示目标收到，`completed` 才表示 Turn 结束。
2. 每个状态迁移必须写 `events`，事件类型见 EVENT-CONTRACT。
3. `completed` 更新必须带 `WHERE status IN ('running','claimed')`，禁止无条件 UPDATE（现有 `mark_completed` 为无条件，需修）。
4. 成员被移除后，其 `queued` 投递必须转 `cancelled`，Worker 取到 `cancelled` 直接丢弃，不执行。
5. 崩溃恢复：`claimed` / `running` → `uncertain`，不自动重放，等人工确认（现有 `recover_startup` 保持）。
