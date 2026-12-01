# P0 修复方案：群组用户连发第二条被丢弃

- 日期：2026-12-01
- 状态：方案定稿，待 A 线实施
- 关联：`docs/audit/R3-MESSAGE-ARCH-AUDIT-B.md` P0-1
- 性质：**功能修复**，按纪律在 `G:\AW-GROUP` 实施，主树只验收

## 1. 根因（比审计结论更进一步）

审计初判是"去重键对 NULL 失效"。复核后要纠正一句：**不是数据库约束拦的，是代码里那段 `IS NULL` 检查拦的**。

证据一：直接绕过仓储层，往 `deliveries` 插两行 `(c1, NULL, s_a)`，两行都成功。

```
DB 层直接插入两条 NULL 源 -> 落库行数: 2   raw1 raw2
```

SQLite 的多列 `UNIQUE(collaboration_id, source_turn_id, recipient_session_id)` 对 NULL 不生效（NULL 与 NULL 不视为相等），所以表结构本身没问题。

证据二：走仓储层时，第二次返回 `重复投递已忽略`，来自这段手动查询：

```python
# repositories.py:1105-1111
duplicate = conn.execute(
    "SELECT id FROM deliveries WHERE collaboration_id=? AND source_turn_id IS ? "
    "AND recipient_session_id=?",
    (collaboration_id, source_turn_id, recipient_session_id),
).fetchone()
if duplicate is not None:
    return None, "重复投递已忽略"
```

`IS` 是 SQLite 的空值安全比较，`NULL IS NULL` 为真——于是所有 `source_turn_id IS NULL` 的用户消息共用一个"重复键"。

## 2. 修复（3 行，零迁移）

只对**派生投递**（接力）做去重；用户发起的投递每次都要送达。

```diff
--- a/src/agent_workbench/storage/repositories.py
+++ b/src/agent_workbench/storage/repositories.py
@@ -1102,11 +1102,15 @@ class DeliveryRepository:
             if collab is None:
                 return None, "协作不存在"
             if collab["status"] != "running":
                 return None, f"协作状态为 {collab['status']}，不能继续投递"
-            duplicate = conn.execute(
-                "SELECT id FROM deliveries WHERE collaboration_id=? AND source_turn_id IS ? "
-                "AND recipient_session_id=?",
-                (collaboration_id, source_turn_id, recipient_session_id),
-            ).fetchone()
-            if duplicate is not None:
-                return None, "重复投递已忽略"
+            # 只有派生投递（接力）需要按来源 turn 去重。用户发起的投递
+            # source_turn_id 为 NULL，每一次都该送达；SQLite 多列 UNIQUE
+            # 对 NULL 本身不生效，跳过检查不会产生重复行。
+            if source_turn_id is not None:
+                duplicate = conn.execute(
+                    "SELECT id FROM deliveries WHERE collaboration_id=? AND source_turn_id=? "
+                    "AND recipient_session_id=?",
+                    (collaboration_id, source_turn_id, recipient_session_id),
+                ).fetchone()
+                if duplicate is not None:
+                    return None, "重复投递已忽略"
```

非 NULL 分支同时把 `IS ?` 改成 `=?`：非空比较用等号语义更明确，SQLite 下行为一致。

### 为什么不动表

- 现有 `UNIQUE` 对 NULL 放行，正是想要的行为；
- 重建表（SQLite 改约束要 12-step）风险远大于收益；
- 迁移会牵动 A 线正在跑的分支。

## 3. 需要补的测试（两条）

### 3.1 回归：用户连发两条都要送达

```python
@pytest.mark.asyncio
async def test_group_user_consecutive_messages_both_delivered(tmp_path):
    """用户连发两条给同一成员：两条都必须落库并投递（P0 消息丢失回归）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _group(repo, manager)          # s_user / s1 / s2
        first = await manager.send_group_message(group.id, "s_user", "第一条")
        second = await manager.send_group_message(group.id, "s_user", "第二条")
        assert first["status"] == "queued" and first["delivered"] == 1
        assert second["status"] == "queued" and second["delivered"] == 1
        pending = [d for d in repo.deliveries.list_pending() if d.collaboration_id == group.collaboration_id]
        assert len(pending) == 2
        assert len({d.body for d in pending}) == 2
    finally:
        await manager.shutdown()
```

### 3.2 防回归：同一 turn 的重复完成事件仍只投递一次

已有 `test_relay_idempotency_survives_restart_semantics`（`tests/test_group_r3a.py:105`）覆盖，`source_turn_id="t1"` 非空，改后应继续通过。**不改这个测试**，用它证明去重对派生投递仍然有效。

## 4. 影响面核对

| 调用点 | source_turn_id | 改后行为 |
|---|---|---|
| `group_ops.send_group_message`（用户发言） | `None` | 每次插入，不去重 ✅ 目标 |
| `group_ops._advance_group_relay`（接力） | `turn.id` | 仍去重 ✅ 不变 |
| `collaboration_ops.send_from_collaboration` | 调用方传入，可能为 None | 若为 None 则不再去重——需确认 A2A 手动发送是否依赖这个去重 |
| 其他 `bus.enqueue` 调用 | — | 需在实施时 grep 全部调用点 |

**实施前必须做**：`grep -rn "bus.enqueue(" src/` 列出全部调用点，逐个确认 `source_turn_id=None` 的那几个是否期望"每次送达"。若某个调用点依赖 NULL 去重，给它传显式唯一值，而不是回退本次修复。

## 5. 验收标准

1. 新增测试通过；`tests/test_group_relay.py` 11 条全过；全量 pytest 从 451 增至 **453 passed / 1 skipped**。
2. 真机（e2e 脚本）：建群 → 连发两条 → `deliveries` 该协作下恰好 2 行 → 两个成员各自收到一条，正文不同。
3. `GET /groups/{id}/messages` 能看到两条用户消息，顺序为发送顺序。
4. 重复完成事件回归测试仍绿（去重未被削弱）。
5. 提交信息前缀 `R3-A13:`，单提交，含代码 + 两条测试。

## 6. 不做的事（明确边界）

- 不改 `deliveries` 表结构，不重建唯一约束。
- 不改 `source_turn_id` 的语义（仍是 turn id 或 NULL）。
- 不顺手做分页、`group_messages` 表、成员校验——那些在审计报告里各自独立，别混进这个 P0 提交。

## 7. 归属与顺序

- 实施：A 线（`G:\AW-GROUP`），因为主树按纪律不写功能代码，且 A 的分支正在活动，我去主树改会造成双线分叉。
- 优先级：**高于 WB-A12 前端审计**。先修 P0，再做只读审计。
- 验收：B 线按第 5 节逐条核，另加真机连发两条的实际投递核对。
