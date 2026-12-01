# R3-MSG 后端交付报告（Agent B）

- 日期：2026-12-02
- 主线：`feature/flutter-migration`（主树 `G:\AgentWorkbench`）
- 功能树：`G:\AW-MSG-B` / `feature/message-backend`（基点 `fcd9c48`）
- 契约：`docs/messaging/`（ARCHITECTURE / MESSAGE-CONTRACT / API-CONTRACT / EVENT-CONTRACT / STATE-MACHINE / ACCEPTANCE）
- 对照依据：用户下发的《AgentWorkbench R3 统一消息系统建设任务书》"Agent B：后端"一节

## 1. 任务书逐条对照

| 任务书要求 | 状态 | 证据 |
|---|---|---|
| 修复用户连续发言导致的 P0 消息丢失 | 完成 | `repositories.py:enqueue_checked` 去重只在 `source_turn_id` 非空时生效；`tests/test_messaging_r3.py::test_consecutive_user_messages_are_not_deduplicated` |
| 建立独立 Group Message 持久化实体 | 完成 | Migration 14：`conversations` + `conversation_messages` |
| 统一消息 Repository | 完成 | `messaging/conversations.py::ConversationStore.append()` 为唯一写入入口 |
| Message 与 Delivery 关联 | 完成 | `deliveries.message_id`（Migration 14 加列）+ `attach_delivery()` |
| Delivery 状态机 | 一期落地 | 保留底层值，API 暴露 `stage` 映射，见 STATE-MACHINE.md 第 3 节 |
| 消息分页 | 完成 | 游标 `before` + `limit`，D3 测试 600 条完整翻页 |
| 成员移除后的投递取消 | 完成 | `cancel_for_recipient_sessions()`，只取消 `queued` |
| 消息 API 与事件系统 | 完成 | 5 条新路由；`message.created/delivered/cancelled/retrying` 等 7 个事件登记 |
| 幂等、重试和重启恢复 | 完成 | `client_message_id` 唯一索引；`retry_failed()`；`recover_startup()` 保持 uncertain 不重放 |
| 后端测试 | 完成 | 新增 6 条，全量 457 passed / 1 skipped |
| 真实 Agent 接力验收 | **未完成** | 属阶段 M4，需前端接入后与 A 线联调 |

## 2. 数据模型（Migration 14）

```sql
conversations(id, type, ref_id, title, created_at, updated_at, UNIQUE(type, ref_id))
conversation_messages(
  id, conversation_id, sequence, sender_id, sender_type, content,
  source_session_id, source_turn_id, delivery_id, target_session_id,
  causation_id, client_message_id, status, metadata_json, created_at,
  UNIQUE(conversation_id, sequence)
)
-- 唯一索引：client_message_id 非空时 (conversation_id, client_message_id) 唯一
-- deliveries 新增 message_id 列 + 索引
```

`conversations.id` 直接使用 `group:<group_id>` / `direct:<session_id>`，与 DTO 字段一致。
**未改动** `messages` 表、`deliveries` 既有列语义，回滚只需 drop 两张新表。

## 3. P0 修复

旧逻辑（`repositories.py:1105`）：

```sql
SELECT id FROM deliveries
WHERE collaboration_id=? AND source_turn_id IS ? AND recipient_session_id=?
```

用户消息 `source_turn_id=None`，SQLite 中 `NULL IS NULL` 为真 → 第二条即被判重复。

新逻辑：

```python
if source_turn_id is not None:
    duplicate = conn.execute(
        "SELECT id FROM deliveries WHERE collaboration_id=? AND source_turn_id=? "
        "AND recipient_session_id=?",
        (collaboration_id, source_turn_id, recipient_session_id),
    ).fetchone()
```

语义：用户点一次发送就该送达一次；只有系统派生的接力投递才需要去重。
`UNIQUE(collaboration_id, source_turn_id, recipient_session_id)` 对 NULL 放行，正是想要的行为，无需重建表。

## 4. API

新增 5 条（`api/routers/conversations.py`，已登记 `feature-parity.json`，当前 162 条路由）：

- `POST /conversations/{id}/messages` → 201 / 200（幂等命中）
- `GET /conversations/{id}/messages?limit=&before=` → `{items, has_more, next_before}`
- `GET /messages/{id}` → 消息 + 投递
- `GET /messages/{id}/deliveries` → 投递列表（含 `status` 与契约态 `stage`）
- `POST /messages/{id}/retry` → 202；无可重试投递返回 409

兼容门面：`GET/POST /groups/{id}/messages` 保留，内部调用新核心；读接口优先返回统一表，历史群组通过懒迁移回填（`_backfill_if_needed`）。

## 5. 真实 HTTP 冒烟（独立数据目录，真实后端进程）

```
port 56328
m1_status=delivered  m1_sequence=1  m1_deliveries=1
m2_sequence=2        m2_deliveries=1          ← P0 修复：两条都投递
duplicate_same_id=true                       ← client_message_id 幂等
page_total=2  page_sequences=1,2  has_more=false
detail_sender_type=user  deliveries_count=1  delivery_stage=delivered
legacy_count=2  legacy_sender=用户,用户        ← 旧接口兼容
```

## 6. 测试

- 新增 `tests/test_messaging_r3.py`：6 条（D1/D2/D3/D4/D5、R1、R3）
- 更新 `tests/test_harness_budget.py`：迁移版本断言 13 → 14
- 全量：**457 passed / 1 skipped**（基线 451 + 6）
- 门禁：`check_boundaries.py --json` → routes 162，violations 0，passed true

## 7. 已知限制（不得当作已完成）

1. **Direct 消息未迁移**：仍走 `messages` 表，`GET /conversations/direct:*` 做 DTO 映射，不写入统一表（契约明确二期）。
2. **Delivery 状态未改名**：底层仍是 `queued/claimed/running/completed/...`，`stage` 只是 API 映射；`delivered` 与 `acknowledged` 一期合并为 `claimed`。
3. **群组仍由两方 `collaborations` 承载**：N 方语义未拆表（契约三期）。
4. **前端未接入**：5 条新路由在 `feature-parity.json` 中登记为 `R3-MSG` 缺口，A 线接入后必须删除对应 known_gaps 条目。
5. **真实 Agent 接力未验收**：需要两个真实模型会话 + Release 前端，属 M4，不在本提交范围。
6. **懒迁移回填是读时写库**：同一群组首次读取时写一次历史，进程内 set 去重；多进程并发场景未覆盖。

## 8. 回滚

```powershell
# 代码回滚
git revert <merge-sha>
# 数据库回滚（新增表，不删旧表）
DROP TABLE IF EXISTS conversation_messages;
DROP TABLE IF EXISTS conversations;
-- deliveries.message_id 可保留（旧代码忽略该列）
```

## 9. 给 A 线的接入清单

1. 读契约：`docs/messaging/MESSAGE-CONTRACT.md`、`API-CONTRACT.md`、`STATE-MACHINE.md`。
2. 群组改走 `POST /conversations/{group_id}/messages`（`content` / `sender_session_id` / `mentions` / `client_message_id`）。
3. 历史改走 `GET /conversations/{group_id}/messages?limit=50&before=<sequence>`，用 `has_more`/`next_before` 上翻。
4. 状态只读 `stage`（queued / delivered / processing / completed / failed / cancelled / retry），不要解析 `status`。
5. 前端发送必须生成稳定的 `client_message_id`（重试同一 id，服务端返回 200 + 既有消息）。
6. 接入完成后：删除 `feature-parity.json` 中 5 条 `R3-MSG` known_gaps，并给这 5 条路由绑定真实 UI 调用。
