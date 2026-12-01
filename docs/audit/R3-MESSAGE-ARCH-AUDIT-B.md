# R3 消息架构专项审计（后端 / Agent B 专项）



* 日期：2026-12-01

* 审计人：B 线（主控）

* 性质：**只读审计，未修改任何业务代码**

* 证据标准：每条结论必须落到 `文件:行号` 或运行时实测输出；无证据的写成 "未验证"，不进缺陷列表

## 0. 一句话结论

群组与单独会话**没有共用一套消息模型**：群组时间线是运行时对成员 Session `messages` 表的**聚合视图**，没有自己的消息实体。这个设计本身能工作，但带来 4 个真实问题，其中 1 个是**可复现的消息丢失**（用户连发第二条被静默去重），不是理论风险。

## 1. 实体关系（从代码与迁移读出）



```
agent_groups ──1:1── collaborations           (agent_groups.collaboration_id)
     │                    │
     │                    └──1:N── deliveries   UNIQUE(collaboration_id, source_turn_id, recipient_session_id)
     │                                  │
     └──1:N── group_members             └──0:1── turns.source_delivery_id
                   │
                   └──N:1── sessions ──1:N── turns ──1:N── messages
                                                 │            (messages 只有 session_id，无 group_id)
                                                 └── collaboration_id → 群组归属的唯一锚点
```

关键事实：



| 事实                                                           | 证据                                                              |
| ------------------------------------------------------------ | --------------------------------------------------------------- |
| **没有 group\_messages 表**，群组消息靠聚合                             | `migrations.py:73-85` 只有 `messages(session_id, seq)`            |
| 群组消息 = 成员 session 中 `turn.collaboration_id == 群组 collab` 的消息 | `group_ops.py:116-153`                                          |
| 群组用**两方** collaborations 承载 N 人                              | `group_ops.py:187-197` initiator = 第一个 speaker，partner = 第二个    |
| 用户发言的 delivery 不带来源 turn                                     | `group_ops.py:407` `source_turn_id=None`                        |
| 接力 delivery 带来源 turn                                         | `group_ops.py:474-485` `source_turn_id=turn.id`                 |
| turn 回填 delivery                                             | `turn_lifecycle.py:99` `source_delivery_id=request.delivery_id` |

## 2. 完整时序（用户群组发言 → UI 回显）



```
POST /groups/{id}/messages
  → GroupOpsMixin.send_group_message              group_ops.py:368
  ① ensure_worker(sender).enqueue_user(text, collaboration_id)   :389
       └→ 写入 sender session 的 messages（role=user）
  ② bus.enqueue(source_turn_id=None) → deliveries 行 + wake      :402-413
       └→ repositories.enqueue_checked：校验 collab=running、查重、budget  :1075-1136
  ③ 目标 worker: claim_next → 校验 collab.status=running           session_worker.py:176-186
  ④ TurnRequest(delivery_id...) → turns 行（collaboration_id, source_delivery_id）
  ⑤ 执行 → assistant message 写入目标 session
  ⑥ on_turn_completed → _advance_group_relay → 下一棒 delivery     group_ops.py:434-502
  ⑦ WS 事件 → Flutter 重新拉 GET /groups/{id}/messages → 重新聚合
```

每一步的异常处理：



| 环节                       | 失败行为                      | 证据                          |
| ------------------------ | ------------------------- | --------------------------- |
| ② 协作非 running            | 不投递，返回原因                  | `repositories.py:1103-1104` |
| ② 重复键                    | 静默忽略，返回 "重复投递已忽略"         | `repositories.py:1105-1111` |
| ③ claim 后协作已暂停 / 结束      | 放回 queued，不执行，等 resume 唤醒 | `session_worker.py:179-186` |
| ⑥ 完成事件但 DB 行不是 completed | 不接力                       | `group_ops.py:447-449`      |

## 3. 缺陷清单（分级 + 证据）

### P0-1：用户连发两条，第二条被静默丢弃（**已实测复现**）



* **机制**：`send_group_message` 对用户消息传 `source_turn_id=None`（`group_ops.py:407`）；去重 SQL 用 `source_turn_id IS ?`（`repositories.py:1105-1108`），SQLite 中 `NULL IS NULL` 为真，于是 "同一发送者 → 同一接收者" 的第二条命中重复键。

* **实测**（临时库，`%TEMP%\aw-audit-dup.py`）：



```
第 1 条 -> delivery=OK dlv_a1  reason=ok
第 2 条 -> delivery=None       reason=重复投递已忽略
落库行数 2（一条 NULL 源、一条 turn_1 源）
```



* **用户可见后果**：连着说 "先做 A"" 再做 B"，或连续两次 @ 同一 Agent，只有第一条到达对方；接口返回 `delivered: 0`，但发送者自己的会话里两条都在，界面看起来发出去了。

* **这正是 "用户发言看起来成功、Agent 实际没收到" 的路径。**

### P0-2：群组时间线没有独立实体，是聚合视图



* 证据：`group_ops.py:116-153`；`messages` 无 `group_id`。

* 后果（已确认，非推测）：

1. **历史会被截断**：`GET /groups/{id}/messages` 只有 `limit`（1–5000，默认 500），**没有 cursor/offset**（`groups.py:116-123`），超过上限的早期消息无法翻到。

2. **成员顺序不可控**：聚合后按 `created_at` 字符串排序（`group_ops.py:152`），并发接力同毫秒写入时顺序不稳定。

3. **群组消息没有自己的 ID**：返回的 `id` 是原 session 的 message id，前端无法用它做群组级引用 / 重放。

4. **删成员 session 会带走群组历史**：`messages.session_id` 是 `ON DELETE CASCADE`（`migrations.py:75`），该成员历史从群组时间线里直接消失。

### P1-1：移除成员不取消其已入队的投递



* 证据：`remove_member`（`group_ops.py:320-338`）只删 `group_members` 行、重建链边，**不 cancel deliveries**；`session_worker.py:179-186` 只校验 `collab.status == running`，不校验收件人是否仍是成员。

* 后果：被移除的成员如果队列里有 queued 投递，仍会执行一次，并把输出写回群组时间线。

### P1-2：群组用两方 collaboration 承载，语义失真



* 证据：`create_group` 把第一个 speaker 当 `initiator`、第二个当 `partner`（`group_ops.py:187-188`），N 人只在 `member_session_ids` + `collab_edges` 里体现。

* 后果：任何读 `collaborations.initiator/partner` 的地方（协作视图、拓扑页）对群组都只显示前两人；`collaborations` 的预算 / 轮次语义也挂在两方模型上。

### P1-3：用户消息没有 delivery 关联，无法回答 "是否已投递"



* 证据：用户消息写进 sender session 的 `messages`；对应投递是独立的 `deliveries` 行，两者之间**没有外键**（delivery 的 `source_turn_id` 为 None，message 也不知道自己的 delivery\_id）。

* 后果：正是你列的第 4 条诉求 ——"这条消息是否已投递、被谁处理" 目前无法从数据里直接回答，只能靠正文比对。

### P2-1：接力去重依赖进程内 set



* `_group_delivered_turns`（`group_ops.py:455-463`）重启即失效，靠 DB 唯一键兜底。功能正确，但内存与 DB 两套去重语义不一致，维护时容易误判。

### P2-2：delivery 状态更新不是状态机



* `mark_completed` 无条件 `UPDATE`（`repositories.py:1163-1167`），已完成的可被再次标记，没有合法迁移校验。

## 4. 已确认 "是设计、不是缺陷" 的部分



| 现象                  | 判断                                                                       |
| ------------------- | ------------------------------------------------------------------------ |
| 群组消息出现在成员单独会话里      | 设计使然：成员 session 就是执行上下文，接力正文写进该 session 的 messages                       |
| 一个 session 同时属于两个群组 | 允许（真库中 `sess_db80781f05fa42bf` 同时属于「3211」和「agent 工作组」），时间线按 collab 过滤，不串 |
| 暂停 / 结束后队列里的投递不执行   | 正确：`session_worker.py:179-186` 会放回 queued                                |
| 单独会话私聊不进群组时间线       | 正确：`turn.collaboration_id` 为空即被过滤掉                                       |

## 5. 上下文隔离评估



| 维度    | 现状                                                             | 结论                     |
| ----- | -------------------------------------------------------------- | ---------------------- |
| 模型上下文 | 成员各自 Pydantic AI 会话，群组只传 "公开输出 + 群组目标" 文本                      | 隔离成立，没有把 A 的完整上下文复制给 B |
| 权限    | 每成员独立 `permissions_json`                                       | 隔离成立                   |
| 工作区   | 群组可设 workspace，仅对**无 workspace** 的成员回填（`group_ops.py:220-225`） | 隔离成立，且有保护              |
| 消息可见性 | 群组视图聚合成员消息，成员单独视图看得到群组内容                                       | 共享，需在文档里写明这是有意的        |

## 6. 测试覆盖



| 已有                           | 位置                                    |
| ---------------------------- | ------------------------------------- |
| 接力只由 completed 触发、失败 / 取消不接力 | `tests/test_group_relay.py`           |
| 重复完成事件不重复接力                  | 同上                                    |
| 暂停后不接力、停止后终态                 | 同上（A7 新增）                             |
| 投递唯一键                        | `tests/test_multi_collaboration.py` 等 |



| 缺口                 | 说明                      |
| ------------------ | ----------------------- |
| **用户连发两条**         | 没有任何测试覆盖 ——P0-1 就是这样漏掉的 |
| 移除成员后残留投递          | 无测试                     |
| 群组消息分页 / 截断        | 无测试                     |
| 删除 session 后的群组时间线 | 无测试                     |

## 7. 推荐架构（与你提出的三层一致，但按现状给最小改动路径）

不动现有表结构也能先修 P0：



1. **修 P0-1**：用户消息去重键改为 "每次发言生成一个 speech\_id 作为 source\_turn\_id 的等价物"，或把 `send_group_message` 的 `source_turn_id` 设为新生成的 `msg_…`（语义上它确实是这次发言的来源）。代价：一个字段 + 一行代码。

2. **补分页**：`group_messages` 增加 `before` 游标（按 `(created_at, id)` 键集分页），不改表。

3. **补成员校验**：`claim_next` 前校验 recipient 仍在 `group_members`，或在 `remove_member` 里 `cancel_for_collaboration` 该成员的 queued 投递。

4. **中期**：新增 `group_messages` 表（group\_id、message\_id、sender、delivery\_id、turn\_id、created\_at），聚合视图改为 "写入时双写、读取时走本表"，解决历史截断、删除级联、无群组消息 ID 三个问题。

5. **长期**：`collaborations` 拆出 `group_collaborations`（N 方），两方模型只服务 A2A。

## 8. 未验证项（明确不写进缺陷）



* 删除 session 时是否清理 `group_members` 残留：代码路径在 `deletions.delete()`，本次未逐行核到，真库查询显示当前无孤儿成员。

* 前端是否存在重复订阅导致同一消息渲染两次：属 Agent A 专项，本报告不涉及。

* 高并发下 `created_at` 同毫秒排序错位的实际发生频率：未压测。