# 统一消息架构（R3-MSG）

- 冻结时间：2026-12-02
- 冻结人：主控（B 线）
- 依据：用户下发的《AgentWorkbench R3 统一消息系统建设任务书》
- 状态：**已冻结**。A 线（前端）以本目录四份契约为开发依据，B 线（后端）按此实现。
- 变更规则：任何一方发现契约不足，只能提交变更建议（写入 `.handoff/*/CONTRACT-CHANGE-*.md`），不得自行改契约或改对方代码。

## 1. 目标

把现有"多个聊天窗口 + 一套 session 消息表"升级为：

```
统一消息内核                      两种会话视图
─────────────────────            ─────────────────
conversations  (会话主体)   ──┬── Direct Conversation（单独会话，兼容现有 Session）
conversation_messages       └── Group Conversation（群组，独立持久化时间线）
deliveries    (投递)
turns         (执行)
events        (通知/重放)
```

## 2. 六个概念，互不替代

| 概念 | 定义 | 一期归属 |
|---|---|---|
| Conversation | 会话主体，`direct` 或 `group` | 新表 `conversations` |
| Message | 统一消息实体，有自己 id 与 sequence | 新表 `conversation_messages` |
| Delivery | 一次投递记录（可重试） | 现有 `deliveries` |
| Turn | 一次模型执行 | 现有 `turns` |
| Event | 状态变化通知 | 现有事件目录 |
| Session | Agent 的执行容器（历史 + 上下文 + 权限） | 现有 `sessions`，不变 |

**硬约束**：Message 与 Delivery 不合并成一张表。群组消息不能只靠聚合成员 session 的 `messages` 得到。

## 3. 分期（避免一次迁移全部历史）

| 期 | 内容 | 状态 |
|---|---|---|
| 一期 | Group 消息独立持久化；P0 连发丢消息修复；游标分页；成员移除取消投递 | 本轮实施 |
| 二期 | Direct 消息接入统一表（双写 + 回填），旧 `messages` 表降级为执行日志 | 未排期 |
| 三期 | `collaborations` 拆出 N 方 `group_collaborations` | 未排期 |

一期**不动** `messages` 表结构，Direct 历史保持原样。

## 4. 数据关系

```
conversations (type, ref_id)  type=group → ref_id=agent_groups.id
     │                                    type=direct → ref_id=sessions.id
     └─1:N─ conversation_messages (conversation_id, sequence, message_id)
                │
                └─0:1─ deliveries.id（该消息触发/对应的投递）

agent_groups ──1:N── group_members ──N:1── sessions
agent_groups.collaboration_id ──1:N── deliveries
deliveries.source_turn_id ──0:1── turns.id
```

## 5. 读写边界

- **写**：只有 `MessageService.append()` 一个入口。群组现有 `send_group_message`、接力回写、旧 API 都改为调它，不允许第二套写入逻辑。
- **读**：群组视图只读 `conversation_messages`；成员单独会话视图仍读该 session 的 `messages`。
- **旧接口**：`GET/POST /groups/{id}/messages` 保留为兼容门面，内部转调新核心，行为与 `POST /conversations/...` 完全一致。

## 6. 文件所有权

| 范围 | A（前端） | B（后端） | 主控 |
|---|---|---|---|
| `frontend/lib/ui/**` | 写 | 只读 | 验收 |
| `frontend/lib/core/**`（store/api_client） | 写 | 只读 | 验收 |
| `src/agent_workbench/**` | 只读 | 写 | 验收 |
| `storage/migrations.py` | 只读 | 写 | 验收 |
| `api/schemas.py`、`events/catalog.py` | 只读 | 写 | 验收 |
| `frontend/feature-parity.json` | 提供前端证据 | 负责路由登记 | 审核 |
| `docs/messaging/**` | 提变更建议 | 提变更建议 | 唯一修改者 |

## 7. 工作树

| 线 | 路径 | 分支 | 基点 |
|---|---|---|---|
| A | `G:\AW-MSG-A` | `feature/message-frontend` | `f587e5a` |
| B | `G:\AW-MSG-B` | `feature/message-backend` | `f587e5a` |
| 集成 | `G:\AW-MSG-INT` | `feature/message-integration` | 主控建 |

禁止在对方工作树内 checkout / stash / 改文件；测试必须用各自独立数据目录。
