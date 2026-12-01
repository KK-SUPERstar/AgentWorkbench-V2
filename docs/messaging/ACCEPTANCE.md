# 验收标准（ACCEPTANCE）

四个维度都要过，不以 pytest 全绿为唯一结论。

## 1. 数据正确性

| 编号 | 条件 | 证据形式 |
|---|---|---|
| D1 | 群组连发 3 条，落库 3 条，`sequence` 为 1/2/3 且唯一 | pytest + 数据库查询输出 |
| D2 | 成员 Session 删除后，群组历史条数不变 | pytest（建组→发消息→删 session→查历史） |
| D3 | 600 条消息可翻页取回全部，无跳号无重复 | pytest 循环分页断言 |
| D4 | 同一 `client_message_id` 重复提交只落 1 条，返回 200 | pytest |
| D5 | 用户消息 `source_turn_id` 恒为 null，接力消息非 null | pytest |

## 2. 投递可靠性

| 编号 | 条件 |
|---|---|
| R1 | 同发送者→同接收者连发 2 条，两条都产生 delivery（P0 回归） |
| R2 | 系统派生投递（source_turn_id 非空）重复入队仍只 1 条 |
| R3 | 移除成员后，其 queued 投递变 cancelled 且不被执行 |
| R4 | `failed` 投递可 retry，retry 后产生新 attempt 且状态回 queued |
| R5 | 重启后 `claimed`/`running` 转 uncertain，不自动重放 |

## 3. 前端一致性（A 线负责，B 提供 API 证据）

| 编号 | 条件 |
|---|---|
| F1 | Direct 与 Group 视图使用同一 DTO，切换不串线 |
| F2 | 消息状态只依据 `stage` 渲染，不猜 |
| F3 | 断线重连后无重复、无缺失 |

## 4. 系统稳定性

| 编号 | 条件 |
|---|---|
| S1 | Release 真实启动，两个真实 Agent 完成 ≥5 轮接力 |
| S2 | 用户执行期间插话，后续 Turn 体现该输入 |
| S3 | @ 指定成员只有该成员收到 |
| S4 | 强制结束后端再启动，未完成投递可恢复且不重复执行 |

## 5. 交付纪律（每个提交必须附）

- 提交 SHA
- 文件修改范围
- API / 事件变更
- 数据库迁移说明（版本号 + 回滚方式）
- 测试结果原文（pytest 汇总行）
- 已知限制

## 6. 回滚

- Migration 14 新增表，不删不改旧表 → 回滚只需 drop `conversations` / `conversation_messages`，旧路径立即可用。
- API 新增路由，旧路由保留 → 前端可随时退回旧接口。
