# 长期记忆系统 M3 端到端验收报告

范围：12 条记忆链路端到端验收（真实迁移后 SQLite + 真实服务层 + 真实控件）、M2 授权对话框弱点补强、分批 Git 提交。
本轮不新增功能、不改后端判定语义、不改 G0 冻结值、未 `git push`、未 revert/checkout 在途改动。

## 0. 测试与替身边界声明

### 0.1 真实部分
- 数据库：每个用例在 `tmp_path` 临时目录经 `AppService.create()` 走真实 `Database` + `apply_migrations`（Migration 10 六表），断言直接查真实仓储/SQLite。
- 服务层：`AppService`、`MemoryAccessPolicy`、仓储、`SessionDeletionService`、`SessionWorker`/`RuntimeManager` 均为真实实现。
- 控件：`MemoryCenterPage`、`SpaceBrowser`、`EntryEditDialog`、`GrantDialog`、`Composer`、`MainWindowV2` 均为真实 Qt 实例；QApplication 离屏运行。

### 0.2 替身部分（仅限两类边界）
- **外部模型端点**：用例 1 通过 `FakeAdapter` 替换 `session_worker.create_adapter` 返回的适配器，不发任何上游 HTTP 请求；`FakeAdapter` 返回固定文本。Runtime 队列、worker 循环、turn 落库、自动记录回调、授权判定链路全部真实。
- **模态事件循环**：对话框不调用阻塞的 `exec()`；真实 `GrantDialog`/`EntryEditDialog` 实例、真实控件取值、真实校验路径保留，仅绕过模态阻塞等待。
- 未使用 Mock 服务层、未伪造库内数值；除上述两类外没有桩替换。

### 0.3 全量回归
- 原始输出：`artifacts/acceptance/memory/pytest-m3.txt`。
- 结果：**215 passed, 1 skipped, 0 failed**（140.30s）。
- 记忆相关子集：`test_memory_acceptance.py` 14 例 + `test_memory_interactions.py` 9 例 + 既有记忆套件，合计 56 passed。

## 1. 12 条验收逐条结论

| # | 验收项 | 结论 | 测试名 |
|---|---|---|---|
| 1 | 自动产生 turn_summary/auto，不产生读授权 | 通过 | `test_01_real_runtime_turn_records_auto_summary_without_grant` |
| 2 | 未授权拒读，空上下文 + denied 审计 | 通过 | `test_02_unauthorized_context_empty_and_denied_audited` |
| 3 | 授权后可读，含条目内容 + allowed 审计 | 通过 | `test_03_granted_read_returns_entries_and_allowed_audit` |
| 4 | 撤销即阻，立即为空并新增 denied | 通过 | `test_04_revoke_blocks_immediately_and_denied_audited` |
| 5 | 跨项目/工作组隔离 | 通过 | `test_05_cross_space_isolation` |
| 6 | 退出工作组保留历史 | 通过 | `test_06_leave_workgroup_revokes_read_keeps_history` |
| 7 | 新成员可见空间但需授权 | 通过 | `test_07_new_member_sees_space_but_needs_grant` |
| 8 | 换模型记忆不变仍可读 | 通过 | `test_08_model_switch_preserves_memory` |
| 9 | 删除三选一真实差异 | 通过 | `test_09_delete_session_three_modes`（参数化 3 例） |
| 10 | 重启恢复 + 过期失效 | 通过 | `test_10_restart_rebuilds_grants_entries_audit_and_expiry` |
| 11 | 前端操作真实生效落库 | 通过 | `test_11_real_center_create_edit_and_composer_grant_persist` |
| 12 | Agent 无法绕过 | 通过 | `test_12_agent_registry_has_no_memory_tools_and_instructions_gated` |

### 1.1 自动产生（条目 1）
- 链路：`AppService.create()` → `send_message` → 真实 `SessionWorker` 队列与循环 → `_run_agent` → turn 完成后 `memory_record_provider`（`record_turn_memory`）写会话空间。
- 关键断言原文：
  - `assert len(entries) == 1`
  - `assert len(summaries) == 1` 且 `e["kind"] == "turn_summary" and e["source"] == "auto"`
  - `assert "turn_id:" in summaries[0]["content"]`
  - `assert env.list_memory_grants(session_id=s1.id, include_revoked=False) == []`
  - `assert (await env.memory_context(session_id=s1.id)).strip() == ""`
- 库内实测：会话空间条目 1 条、自动记录摘要 1 条；有效读授权 0 条；未授权注入上下文为空。
- 真/替身：worker、服务层、数据库真实；模型适配器为 `FakeAdapter` 替身。

### 1.2 未授权拒读（条目 2）
- 关键断言原文：
  - `assert context.strip() == ""`
  - `denied = [log for log in logs if log["action"] == "denied"]`；`assert denied`
  - 每条 denied：`log["session_id"] == s1.id`、`log["space_id"]` 非空、`log["reason"]` 非空。
- 库内实测：未授权会话读取候选空间均被策略拒绝，`memory_access_log` 留下带 session_id/space_id/reason 的 denied 记录。
- 真/替身：全真实，无替身。

### 1.3 授权后可读（条目 3）
- 前置：`grant_memory_access(s1.id, project["id"], "read", "persistent")`。
- 关键断言原文：
  - `assert "回答保持简洁，先给结论。" in context`
  - `allowed = [log for log in logs if log["action"] == "inject"]`；`assert allowed`
  - `assert len(grants) == 1 and grants[0]["permission"] == "read"`
- 库内实测：项目空间条目进入注入上下文；授权后注入写 `inject` 审计；该会话项目空间 1 条 read 授权。
- 真/替身：全真实，无替身。

### 1.4 撤销即阻（条目 4）
- 前置：先授权读到内容；再 `revoke_memory_access(session_id, space_id, permission="read")`。
- 关键断言原文：
  - 撤销前 `assert "将被撤销的内容" in (await env.memory_context(...))`
  - 撤销后 `assert context.strip() == ""`
  - `assert any(log["action"] == "denied" for log in logs)`
  - `assert env.list_memory_grants(session_id=s1.id, include_revoked=False) == []`
- 库内实测：撤销后同一会话再次判定立即拒绝；新增 denied 记录；有效授权清空。
- 真/替身：全真实，无替身。

### 1.5 跨空间隔离（条目 5）
- 构造：项目空间、工作组 A、工作组 B；A 会话入 A 组并授 A 组读权，M 会话入 B 组并授 B 组读权；双方均未授项目空间。
- 关键断言原文：
  - A 上下文：`"A 组私有内容" in ctx_a`，且 `"B 组私有内容" not in ctx_a`、`"项目共享内容 P" not in ctx_a`
  - M 上下文：`"B 组私有内容" in ctx_m`，且 `"A 组私有内容" not in ctx_m`、`"项目共享内容 P" not in ctx_m`
- 库内实测：授权按 session×space 绑定；未授权空间的条目不出现在任何一方注入上下文。
- 真/替身：全真实，无替身。

### 1.6 退出工作组保留历史（条目 6）
- 前置：入组 + 授权读到组内条目；`remove_workgroup_member`。
- 关键断言原文：
  - 退出后 `assert (await env.memory_context(...)).strip() == ""`
  - `assert env.repo.memory.entries.get(entry["id"]) is not None`
  - `assert len(env.list_memory_entries(wg["id"], include_deleted=True)) == 1`
  - `assert env.list_workgroup_members(wg["id"], active_only=True) == []`
- 库内实测：退出撤销该会话组读权；组内历史条目不减少（1 条保留）；活跃成员为空。
- 真/替身：全真实，无替身。

### 1.7 新成员继承语义（条目 7）
- 实现如实断言：**加入工作组不自动授予读权**。
- 关键断言原文：
  - `members` 含新会话；`assert (await env.memory_context(session_id=heir.id)).strip() == ""`（入组未授权不可读）
  - 授权后 `assert "需授权才能读到的内容" in (await env.memory_context(...))`
- 库内实测：新成员在成员名册中；未授权时上下文为空；人工授权后条目可见。
- 真/替身：全真实，无替身。

### 1.8 换模型仍可用（条目 8）
- 前置：会话持模型 A，项目条目 + 持久读授权；记录条目 ID、授权 ID、上下文快照；`update_session` 切到模型 B。
- 关键断言原文：
  - `assert env.get_session(s1.id).model_config_id == model_b.id`
  - `[e["id"] for e in after_entries] == [e["id"] for e in before_entries]`
  - `[g["id"] for g in after_grants] == [g["id"] for g in before_grants]`
  - `after_ctx == before_ctx` 且含偏好内容。
- 库内实测：记忆空间/条目/授权与模型配置解耦，换模型后条目集合、授权集合、注入上下文一致。
- 真/替身：全真实，无替身。

### 1.9 删除三选一（条目 9）
- 对照 `application/session_deletion.py::_purge_memory_m0` 真实语义，参数化 `keep / purge_session_only / purge_all`。
- 关键断言原文：
  - 共享项目条目：任何模式 `assert any("项目共享内容" in ...)`。
  - `keep`：会话专属条目保留、授权保留、空间 `active`。
  - `purge_session_only`：会话专属条目删除、授权清空、空间仍 `active`。
  - `purge_all`：会话专属条目删除、授权清空、空间 `archived`。
- 库内实测：三种模式下会话空间条目、项目空间条目、授权、空间归档状态差异与实现一致；对等会话与共享记忆不受影响。
- 真/替身：全真实，无替身。

### 1.10 重启恢复与过期失效（条目 10）
- 前置：服务 1 写项目条目 + 持久授权，调用一次上下文；关闭；服务 2 同数据目录重建。
- 关键断言原文：
  - 重建后上下文含 `"重启后仍在的内容"`；授权 `len(grants) == 1 and grants[0]["mode"] == "persistent"`；审计含 `inject/denied` 记录。
  - 写入一条 `expires_at=2000-01-01` 的过期限时授权：`effective_grant(...) is None`。
  - `prune_expired_memory_grants()` 后过期行 `revoked_at` 非空；项目持久授权仍有效（`mode == "persistent"`）。
- 库内实测：空间/条目/授权/审计跨进程重建；未过期持久授权有效；过期授权判定拒绝并被清理。
- 真/替身：全真实，无替身。
- 观察项（非语义缺陷）：`storage/database.py::execute` 返回 `lastrowid`，UPDATE 的受影响行数被计为 0，因此 `prune_expired`/`revoke` 返回计数为 0；撤销与过期清理实际生效（`revoked_at` 已落库），仅计数返回不准。本轮未改后端，记录待后续修复。

### 1.11 前端操作真实生效（条目 11）
- 记忆中心：真实 `MemoryCenterPage` + 真实 `EntryEditDialog` 收集新建值 → `panel._upsert` 走服务层落库；再用真实对话框编辑已有条目。
- 关键断言原文：
  - 新建：`len(created) == 1` 且 `created[0]["content"] == "中心新建正文 M3"`。
  - 编辑：`edited["content"] == "中心编辑后正文"`。
  - 授权：真实 `GrantDialog` 取值后 `grant_memory_access(...)`；`memory_authorized(s1.id) is True`；read 持久授权 1 条。
  - Composer：`composer.memory_context()["authorized"] is True`，芯片文案含「已授权」。
- 库内实测：界面新建/编辑与直接查库一致；授权落库后芯片刷新为已授权。
- 真/替身：页面、对话框、Composer、服务层真实；对话框模态 `exec()` 未阻塞调用。

### 1.12 Agent 无法绕过（条目 12）
- 关键断言原文：
  - 工具收集器触达能力工具集（`"read_file" in names`）；`MEMORY_TOOL_NAMES.isdisjoint(names)`，覆盖 read/search/write/delete_memory、条目读写、授权/撤销/继承等名称。
  - 未授权 instructions：`"<project-and-shared-memory>" not in unauthorized_text`，且不含记忆正文。
  - 授权后 instructions 含 `<project-and-shared-memory>` 与记忆正文；工具集仍与记忆工具名不相交。
- 库内实测：Agent 工具注册表不含任何记忆工具；注入仅经 `deps.memory_context` 受 `memory_authorized` 门控；未授权时 instructions 不含记忆正文。
- 真/替身：Agent 构建与工具收集真实；未接上游模型。

## 2. M2 授权对话框弱点补强

- 复核结论：`tests/test_memory_interactions.py` 原 `test_grant_action_persists_and_refreshes_chip` 用 `_StubGrantDialog` 整体替换了 `GrantDialog`，窗口槽虽走真实 `grant_memory_access`，但对话框类与控件未被真实走到。
- 补强：新增 `test_real_grant_dialog_persists_grant`（同文件）——窗口槽构造**真实 `GrantDialog`**，预选会话/空间/持续模式；仅把模态阻塞的 `exec()` 替身返回 `True`，真实控件、校验、取值与服务落库路径保留。断言：`memory_authorized` 为真、read 持久授权落库、芯片刷新为已授权。
- 既有断言未放宽；原桩用例保留未改。

## 3. 已实现清单

- 授权模型：默认拒绝；read/write 权限；once/timed/persistent 三模式；once 注入即消费；限时过期；每次判定（含 denied）写审计；授权绑定 session_id × space_id × permission。
- 空间与条目：会话/项目/工作组三类空间；条目 CRUD（软删/恢复/永久删除）；自动记录 turn 摘要；继承/转移/合并与 lineage；关键词检索；归档区。
- 服务层收口：记忆控制面 API 不注册为 Agent 工具；Agent 不自行授权/改权/删除/迁移/继承/导出；注入只经服务层判定后的 `deps.memory_context`。
- UI：记忆中心六区（会话/项目/工作组/归档/授权/审计）；Composer 记忆芯片与状态面板；拓扑详情记忆入口；删除会话三选一 + 二次确认；设置分区（自动记录开关、授权/审计入口、存储档位标注）。
- 生命周期：退出工作组撤销读权但保留历史；入组不自动授读；换模型记忆不变；会话删除三选一；重启后空间/条目/授权/审计重建；过期授权清理。
- 测试与证据：`test_memory_acceptance.py`（14 例）、`test_memory_interactions.py`（9 例）；M3 截图 3 张（13 项目条目、14 授权、14b 审计）。

## 4. 未实现 / 边界清单（含 UI 标注方式）

| 项 | 状态 | UI / 文档标注 |
|---|---|---|
| 云端同步存储 | 未实现 | 设置分区「存储设置」中「云端同步（未实现）」按钮禁用（`memory_center.py` `storage_cloud`）。 |
| 混合存储 | 未实现 | 同分区「混合存储（未实现）」按钮禁用（`storage_hybrid`）。 |
| 条目级授权（单条记忆 ACL） | 未实现 | 授权粒度为会话×空间×权限，无条目级 ACL；UI 未提供条目级授权入口。 |
| 向量/语义检索 | 未实现 | 当前为 SQLite 关键词检索；UI 搜索框为标题/内容关键词匹配。 |
| 项目实体表与多项目隔离 | 未实现 | 项目空间仍按 settings `project_id`（默认 `default`）绑定；项目行副标题标注 `owner=default`。 |
| 手动压缩/重置上下文、压缩事件留档 | 未实现 | 未接入 `ConversationManager.reset` 入口；无压缩可观测事件。 |
| 真实断点续传（大附件/长任务续传） | 未实现 | 无续传机制；附件随会话上下文处理，不提供断点恢复。 |
| 本机用户直读 SQLite 的应用层防护 | 边界（无法在应用层强制） | 应用层无法阻止本机有文件系统权限的用户直接复制/读取 SQLite 文件；这是主机级边界，不在应用内做权限假设。`memory_policy.py` 模块docstring 已如实标注；UI 设置分区注明记忆设置与授权只能由人工在界面修改。 |
| Agent 侧记忆工具 | 已收口（禁止挂载） | harness `Memory` capability 未挂载；工具注册表无记忆 read/search/write/delete 入口。 |

## 5. Git 提交记录

> 两次提交均使用显式路径 `git add <path>`，未使用 `git add -A`/`git add .`；提交前 `git status --short` 复核暂存面；未 `git push`。
> `artifacts/acceptance/new-agent-routes/`、`docs/harness/` 为无关工作区产物，未纳入任何提交。

### 提交 1：M1 收尾
- hash：`7b4a697`
- message：`feat(memory): polish memory center typography and archive evidence`
- stat：11 files changed, 446 insertions(+), 13 deletions(-)。
- 暂存文件：
  - `src/agent_workbench/ui/memory_center.py`
  - `artifacts/acceptance/memory/screenshot_memory_center.py`
  - `artifacts/acceptance/memory/screenshot-log.txt`、`pytest-m1.txt`
  - `artifacts/acceptance/memory/screenshots/01-session.png`、`02-project.png`、`03-workgroup.png`、`04-archive.png`、`04b-archive-confirm.png`、`05-grants.png`、`06-audit.png`

### 提交 2：M2 + M3
- hash：本地 amended 提交，最终值以 `git log --oneline -2` 为准（报告生成时为 `e014e7c`）。
- message：`feat(memory): add composer memory status, workgroup entry, delete modes and end-to-end acceptance`
- stat：23 files changed, 2329 insertions(+), 17 deletions(-)。
- 暂存文件：
  - `src/agent_workbench/ui/components.py`、`focus_window_v2.py`、`main_window_v2.py`、`topology_v2.py`
  - `tests/test_memory_interactions.py`、`tests/test_memory_acceptance.py`
  - `PROGRESS.md`
  - `artifacts/acceptance/memory/M2-REPORT.md`、`M3-REPORT.md`、`pytest-m2.txt`、`pytest-m3.txt`、`screenshot-log-m2.txt`、`screenshot-log-m3.txt`、`screenshot_memory_interactions.py`、`screenshot_memory_acceptance.py`
  - `artifacts/acceptance/memory/screenshots/08-composer-memory-unauthorized.png`、`09-composer-memory-authorized.png`、`10-delete-session-choice.png`、`11-inherit-preview.png`、`12-workgroup-memory-entry.png`、`13-memory-center-project.png`、`14-memory-center-grants.png`、`14b-memory-center-audit.png`

- 复核：两次提交均为显式路径 `git add <path>`；提交前 `git status --short` 复核暂存面，无 `new-agent-routes/`、`docs/harness/` 等无关文件混入；未执行 `git push`。

## 6. 截图清单（`artifacts/acceptance/memory/screenshots/`）

| 文件 | 场景 |
|---|---|
| `13-memory-center-project.png` | 真实数据：项目空间条目与 16px 正文详情 |
| `14-memory-center-grants.png` | 授权管理：Alpha 写/读授权落库 |
| `14b-memory-center-audit.png` | 访问审计：Bravo denied 记录与写/授权轨迹 |
