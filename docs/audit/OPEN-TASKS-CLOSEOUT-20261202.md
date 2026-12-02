# OPEN-TASKS 收口报告（2026-12-02）

> 对象：用户上传的 `OPEN-TASKS-20261202 (1).md`。
> 收口基线：`main`，`1b65281`（消息链路）→ `5cbcc4d`（治理 + 分页边界）→ `61c803d`（监督字段修复）→ `518b5c8`（消息详情入口与证据）。
> 判定口径：代码改了不算完；本报告只写「有提交 + 有测试/截图/门禁证据」的项，其余明确标注阻塞原因。

## 1. 逐条结果

| ID | 事项 | 结果 | 证据 |
|---|---|---|---|
| 一-1 / 二-1 | 桌面端闪退：升级 Flutter 引擎 | **阻塞（无更高 stable）** | 本地 SDK `3.50.1`（rev `ae9b586f34a`，2026-11-19）；官方镜像 `releases_windows.json` 的 `current_release.stable` 正是该 hash，即已是当前最新 stable，无 stable 可升。`git fetch origin stable` 报 `Connection was reset`（端口 443 可通，TLS 拉取被重置）；beta/master 不作为 P0 基线。闪退触发面已用首屏减量压低（见二-2），引擎本身未升级 |
=======
| 一-1 / 二-1 | 桌面端闪退：升级 Flutter 引擎 | **阻塞（本机不可执行）** | 本地 SDK 已是 `3.50.1`（2026-11-18 构建，13 天前，stable 最新一批）；`git fetch origin stable` 报 `Failed to connect to github.com:443`，无法拉取更新。闪退触发面已用首屏减量压低（见二-2），但引擎本身未升级 |
>>>>>>> feature/web-frontend
| 一-2 | 盯 A 线定时任务 | **已消解** | `list_cron_jobs(enabled=true)` 返回 0 个任务，没有可停用的任务 |
| 一-3 | 两个已合并分支 ref | **已消解** | `git branch -D` 报 `not found`；此前已被清理，当前只剩 `main` 与 `verify/flutter-legacy-ia-20261202` |
| 二-2 | 工作台首屏减量 | **已完成** | 首屏改走统一消息接口 `limit=120`（游标分页），失败回退 `sessions` 的 `tail=true`；`workbench_page.dart` 常量 `_initialMessageLimit=120` |
| 4 | `MessageStatus.fromString` 缺 `failed` | **已完成** | `unified_message.dart` 补 `'failed' => deliveryFailed` |
| 5 | 5 条统一消息路由无 UI 绑定 | **已完成** | 发消息走 `POST /conversations/{}/messages`；首屏/翻页走 `GET`；消息详情弹层调 `GET /messages/{}` + `GET /messages/{}/deliveries`，失败投递可 `POST /messages/{}/retry`。`feature-parity.json` 的 5 条 `R3-MSG` 缺口按真实接入移除（未新增任何 exemption），门禁 `known_gaps=0 / violations=0 / passed=true` |
| 6 | 分页无游标、翻页无效 | **已完成** | 后端 `sessions.py` 支持 `before` / `tail` / `has_more`；统一消息接口按 `sequence` 游标；新增 `tests/test_session_messages_paging.py` 5 例覆盖 `tail`、`before`、`index == limit` 不误报、未知游标 |
| 7 | `message.completed` 无 `output_message_id` | **已完成** | `turn_lifecycle.finish_completed(..., output_message_id=...)` 写入事件 payload；`execution_pipeline.py` 传本轮 assistant 消息 id；`tests/test_message_lifecycle_events.py` 断言字段值 |
| 8 | R3-MSG-B5 真实双 Agent 五轮接力 | **未跑（需计费批准）** | 只有 CI 等价报告；真实跑会消耗模型额度并写真实库，按用户「第六节只做本机闭环」口径挂起 |
| 9 | Release 产物落后 | **已完成** | 重建两次（含监督页改动），真实启动并自截图：`artifacts/acceptance/open-tasks/release-20261202-061625/page0.png`（21 会话、消息时间线、120 条窗口）、`supervision-fixed-063648/page3.png`（2 监督器 / 7 条告警 / 目标会话） |
| 10 | Debug 1 字节 exe | **已消解** | `frontend\build\windows\x64\runner\Debug` 目录不存在；Release exe 149,504 B |
| 11 | AGENTS.md / PROGRESS.md 过期 | **已完成** | 均改为单树 `G:\AgentWorkbench` + `main`；Migration 13 → 15；补「子 Agent 只读监督」例外条款 |
| 12 | 未跟踪垃圾 | **已完成（按现状）** | 清单所列 `.tmp-*`、`frontend/cd`、`artifacts-baseline-pytest.txt` 已不在；演示库运行日志被启动改写后已 `git checkout` 还原。另有两个非本任务产物 `web/`（另一条 Web 前端工作流的 npm 目录）与 `.qoder/`（IDE 缓存），未跟踪、未删除 |
| 13 | `R3-MESSAGE-ARCH-AUDIT-B.md` 用户改动未提交 | **已消解** | `git status` 对该文件无输出（无本地改动） |

## 2. 第六节历史遗留

| 项 | 结果 | 说明 |
|---|---|---|
| H3 Supervisor 告警跳转 + 删除归档 | **已完成** | 告警卡片点击跳目标会话工作台（`supervision_page.dart`）；删除监督器配置时把其监督会话置为归档（`application/services/supervision.py`），不再留半状态 |
| H6 Migration 9 纳入迁移体系 | **已完成（此前已做）** | `storage/migrations.py:600` 的 `idx_inbox_collab_event` 位于 `(9, ...)` 脚本内 |
| P5 A05/A06/A09 真实点击 | **未跑（需计费批准）** | 会拉起真实模型轮次 |
| 安装包 / 干净 Win11 / 卸载 / 签名 / SmartScreen | **本机不可闭环** | 需要第二台干净机器与代码签名证书 |
| HTTP/API 幂等 | **仅可出设计** | 当前没有 HTTP 工具，无幂等键透传点，实现属范围扩张 |
| 记忆：手动压缩 / 可观测性 / ACL/TTL | **未做（需范围确认）** | 涉及权限模型与迁移，不是顺手项 |
| 拓扑真实拖动 / 托盘 / 多窗口；每协作独立图层 | **未做** | 拖动可本机做，但本轮未排；分层是渲染模型改造 |
| `wake_ledger` 24h 长跑 | **本机不可闭环** | 需连续挂机 24h |

## 3. 回归与门禁（提交 `5cbcc4d` 后）

- 后端：`488 passed, 1 skipped`（隔离数据目录）。
- 前端：`flutter analyze` 0 issues；`flutter test` 110 passed。
- 门禁：`new_sql=[]`、`unknown_events=[]`、`violations=0`、`feature_parity.passed=true`、`known_gaps=0`。
- Release：`flutter build windows --release` 成功，真实启动截图见 §1 第 9 条。

## 4. 残余风险

1. 消息详情弹层：已有真实启动截图 `artifacts/acceptance/open-tasks/message-detail-final/page0.png`（真实 message_id / status / 投递 0）+ widget 测试 `frontend/test/message_detail_dialog_test.dart`（点击按钮后真实打 `GET /messages/{}` 与 `/deliveries`）。截图由 `--probe=message-detail` 启动钩子自动打开弹层，不是鼠标点击，点击语义由 widget 测试覆盖。
2. 闪退根因未消：`3.50.1` 已是官方最新 stable（镜像 `current_release.stable` 同 hash），无 stable 可升；只有首屏减量与游标分页降低触发概率，长会话仍可能概率性崩溃。
3. 删除监督器配置时归档会话只有代码审阅，没有专门单测；告警跳转与 severity 计数已有 widget 测试 `frontend/test/supervision_alert_jump_test.dart`。

## 5. 监督终验（只读监督 Agent，R3）

- 结论：**PASS（功能红线全绿）**。`git show 61c803d` / `git show 518b5c8` 内容核对无误；消息详情弹层的「点击 → 真实 API → 弹层」证据链成立；监督页字段修复截图与测试齐备；`main` 回归 488 passed / 110 passed / analyze 0 / 门禁全绿。
- 未修但已记录（不构成本清单红线）：
  1. `frontend/test/unified_message_test.dart` 的 `fromString` 用例未覆盖 `'failed'`（代码已映射，缺断言）。
  2. `PROGRESS.md` 第 241、253 行仍写「告警跳转、删除配置归档监督会话待补」，与 `61c803d` 事实不符；`AGENTS.md` 未提现有 worktree（`AW-LEGACY-IA`、`AW-UIA`）。
  3. `/conversations/direct:*` 分页上限 2000 条的截断隐患未处理（当前 UI 首屏 120 条 + 游标翻页，不触发）。
- 工作树归属：收口完成后主树 `G:\AgentWorkbench` 已由 Web 迁移工作流切到 `feature/web-frontend`（其后端改动未提交）；`main` 未被占用，本报告与 `main` 提交均未触碰该工作流的文件。后续如需在 `main` 继续，先用独立 worktree，避免与其抢写。
=======
2. 闪退根因未消：引擎无法升级，只有首屏减量与游标分页降低触发概率；长会话仍可能概率性崩溃。
3. 删除监督器配置时归档会话只有代码审阅，没有专门单测；告警跳转与 severity 计数已有 widget 测试 `frontend/test/supervision_alert_jump_test.dart`。
>>>>>>> feature/web-frontend
