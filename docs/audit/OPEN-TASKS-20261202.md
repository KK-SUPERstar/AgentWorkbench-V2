# 未完成任务清单（2026-12-02）

> 口径：只列「事实未完成、且仍需要人动手」的项。已完成并入库的不列。
> 当前 HEAD：`347141a`（`feature/flutter-migration`，单树）；后端 464 passed / 1 skipped；前端 analyze 0 issues、test 104 passed。

## 一、等你拍板才能动（阻塞项）

| # | 事项 | 现状 | 需要你定的事 |
|---|---|---|---|
| 1 | **桌面端闪退** | 已定位为 Flutter 引擎原生崩溃：`agent_workbench_ui.exe` + `flutter_windows.dll`，`0xC0000005 @ 0x3cf46`，与既有 R3-CRASH 同一偏移。A/B 实测：设置页/空库 60s 稳定；工作台页长会话概率触发（8 轮 1 次）；关/开 Impeller 6/6 全存活（与渲染后端无关）；软件渲染退出码变 `0xC0000409`（不干净，不算解决）。RSS 稳定 423MB 不涨 | 三选一：① 升级 Flutter 引擎（P0 锁的 3.50.1 需解冻）② runner 层绕开 Windows 无障碍桥（牺牲无障碍语义）③ 接受概率性崩溃，先做首屏减量降低触发面 |
| 2 | **盯 A 线定时任务已失效** | `G:\AW-GROUP` 工作树已按你要求收回主树，A 线分支 `17d348e` 已并入 `c088c0a`。该定时任务每次触发都只会刷新 `last_check`，永远无内容可验 | 停用，或改指向主树（改用提交/交接单变更触发） |
| 3 | **分支 ref 是否删除** | `feature/group-collaboration`(17d348e)、`feature/message-backend`(b9e8d12) 均已并入主树，ref 仍保留 | 删 or 留 |

## 二、问题已定位、代码未改

1. **闪退本身无任何代码改动**：目前只有证据链与三条候选路线，未落在代码上。
2. **工作台首屏未减量**：`frontend/lib/ui/pages/workbench_page.dart:269` 仍调 `api.messages(sessionId)` 默认 `limit=500`（`api_client.dart:206`），同时拉全量会话事件；RSS 400MB+。改法：降到 ~120 条并更早翻页，改动小、可回退。

## 三、R3 消息链路残留（A/B 两侧）

| # | 缺口 | 位置 / 依据 | 责任侧 |
|---|---|---|---|
| 4 | `MessageStatus.fromString` 缺 `'failed'` 映射，后端发 `failed` 会落 `unknown` | `frontend/lib/core/unified_message.dart:24-37`（已核对，确实没有） | 前端 |
| 5 | 5 条 `/conversations`、`/messages` 路由无 UI 绑定，`feature-parity.json` 仍挂 5 条 `R3-MSG` known_gaps | `docs/audit/feature-parity.json`（routes 162 / gaps 5） | 前端 |
| 6 | 消息分页实际无效：翻页调 `api.messages(limit: 50)`，接口无 `before` 游标，只取最新 50 条 | `workbench_page.dart:361`、`api_client.dart:206` | 前端 + 后端 |
| 7 | `message.completed` 未带 `output_message_id` | 契约表要求；`runtime/turn_lifecycle.py:78 message_payload()` 未输出该字段 | 后端 |
| 8 | `R3-MSG-B5`（真实双 Agent 五轮接力端到端）未跑 | 只有 `docs/audit/R3-B5-CI-EQUIVALENT.md` 的 CI 等价，非真实端到端 | 双方 |

## 四、构建与交付

9. **Release 产物落后**：`frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe` 仍是 12-01 15:25 构建，不含 `347141a`（新建会话按钮修复）、`c088c0a`（A 线前端全量）、`fd8dbda`（事件闭环）。需重构建后再做一次真实启动验收。
10. **Debug 产物同目录异常**：`...\Debug\agent_workbench_ui.exe` 只有 1 字节（疑为构建残留），不要拿它当验收物。

## 五、治理文件与现实不符

11. **`AGENTS.md` 已过期**：仍写「双线并行 / 功能只在 `G:\AW-GROUP` 写 / 主树不写功能代码」，与实际单树冲突；`PROGRESS.md:8` 同样过期。建议同步为单树事实（未获你同意前未改）。
12. **仓库未跟踪垃圾**：`.tmp-admission-*.txt`、`.tmp-analyze-*.txt`、`.tmp-basetemp*/`、`artifacts-baseline-pytest.txt`、`frontend/cd` 等十余项常驻 `git status` 噪声；`artifacts/` 亦有 M/D 改动未处理。
13. **用户侧未提交改动**：`docs/audit/R3-MESSAGE-ARCH-AUDIT-B.md` 有你的本地修改，一直未提交（我没动）。

## 六、历史遗留（非 R3，但确实没做完）

- **P5 真实桌面补测**：A05 多 Agent 协作、A06 长任务暂停/恢复/停止、A09 记忆查看/编辑/删除，均只有 UI，未做真实桌面点击验收。
- **P5 安装包**：干净 Win11 机器、卸载、代码签名、SmartScreen 均未验收（已主动冻结）。
- **监督（Supervisor）**：告警表双击跳转目标 Agent、删除配置时归档监督会话，未补。
- **HTTP/API 幂等**：当前无 HTTP 工具，`server_idempotent` 只是预留分支；接入前需先设计服务端幂等键透传与查询接口。
- **记忆**：手动压缩、压缩可观测性、记忆 ACL/TTL 未实现（`docs/MEMORY-AUDIT.md`）。
- **迁移治理**：`idx_inbox_collab_event` 由 `InboxRepository.__init__` 启动时临时创建，未纳入 Migration 8；Migration 9 需正式纳入迁移体系。
- **拓扑 / 多窗口**：真实鼠标拖动拓扑、托盘、多窗口手工操作仍以 offscreen 冒烟为主；拓扑仍是 Session 节点 + 每协作平行边，未升级每协作独立图层。
- **长时运行**：`wake_ledger` 24h 清理未做长时运行验证。

## 七、建议动手顺序

1. 你定闪退路线（第 1 条）→ 定了立刻改，这是唯一影响日常使用的问题。
2. 顺手做首屏减量（第 2 条），无论选哪条路线都该做，且能降低闪退触发概率。
3. `MessageStatus` 补 `failed` + 重构建 Release（第 4、9 条），半小时内可闭环。
4. 停用/改指向盯 A 线定时任务（第 2 条），避免每天空跑。
5. 治理文件同步（第 11、12 条）放最后，纯整洁性。
