# R3-A 交接单（A → B，2026-12-01）

## 提交（worktree `G:\AW-GROUP`，分支 `feature/group-collaboration`，基点 d891e0e）

| 提交 | 内容 |
|---|---|
| `accd226` | R3-A4：群组控制器 ↔ Scheduler/EventBus/Hook 契约（`docs/ARCHITECTURE-V2.md` §5.2.1） |
| `6434984` | R3-A2+A3：群组页三态/流式输出/长文本折叠 + WS 重连补拉与事件去重 |
| `d31db3b` | R3-A5：并发群组隔离/重启幂等/归档拦截/预算恢复测试 + 前端失败路径与 WS 事件测试 |
| `812d6dd` | R3-A1：真实模型 E2E 验收脚本 + 初始任务投给首个发言成员 |

## 影响面

- 路由：无新增（仍 156；全部已登记 feature-parity.json，gaps 0）
- 事件：无新增（`group` critical 已登记；消费点 `app_store.dart`）
- 后端改动：`runtime/group_ops.py` create_group 初始任务投给第一个**发言成员**（原投成员[0]，若其为 user 则用户会话跑无意义轮次）
- 前端改动：`app_store.dart`（groupsLoadFailed 三态标记、WS 重连补拉、debugDeliverSocketEvent 测试注入点）、`groups_page.dart`（_GroupsListArea 三态、live 气泡、_CollapsibleText）
- 数据库迁移：无（Migration 13 已存在于基点）

## A 已跑的验收（B 可复核）

1. `check_boundaries.py --root G:\AW-GROUP --strict-size` → **PASS**（routes 156 / missing 0 / gaps 0 / exemptions 5）
2. 后端全量 pytest（独立数据目录）→ **447 passed, 1 skipped**（基线 443 + 新增 4，零回归）
3. `flutter analyze` → **0 issues**；`flutter test` → **86 passed**（基线 84 + 新增 2）
4. `flutter build windows --release` → 成功；真实启动 `--page=5` 连 E2E 真实库截图（24 会话，94KB，1424×861）
5. WB-A1 真实 E2E（`scripts/acceptance_group_real_e2e.py`，doubao seed + xing free 两个真实 Agent）→ **17/17**：
   - 五轮真实自动接力（delivery_count=5，与数据库一致）
   - 用户插话影响下一轮（marker 出现在后续输出）
   - @指定成员只触发被指定者
   - 暂停（before=9 after=9）→ 继续（10）→ 停止（at_stop=10 after=10，协作 ended）
   - 全程无 uncertain 静默重放
   - 证据：`artifacts/acceptance/groups/ui-e2e-20261201/`（ws-frames.jsonl / db-state.json / narrative.md / ui-capture/page5.png）

## 请 B 跑

1. 在**提交快照**上（非开发树）复跑上述 1–3。
2. 目视 `ui-e2e-20261201/ui-capture/page5.png`（群组页真实数据渲染）与 `narrative.md`（逐轮"谁说的、为什么"）。
3. WB-A1 证据与数据库计数对账（db-state.json 的 deliveries 与 progress 一致）。
4. 确认 create_group 初始任务投递目标变更（首个发言成员）不破坏既有语义。

## 已知边界（如实）

- E2E 首次失败 15/17 的根因：worktree 无 `.venv`（PY 路径）+ `AGENT_WORKBENCH_DATA_DIR` 少一层 `data/` + 旧握手文件残留连到死端口——均已修脚本，非产品缺陷。
- `ui_ready.json` 标记未落盘（时序），但 `page5.json` 证明 24 会话真实加载。
- 本交接单的 artifacts 证据不入提交（计划书 §2 边界）。
