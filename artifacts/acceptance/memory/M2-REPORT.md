# 长期记忆系统 M2 交付报告

范围：Composer 记忆状态控件、项目/工作组详情记忆入口、删除会话三选一、继承/迁移交互。
全部接真实 AppService 服务层；未改后端判定语义、未改 `ui/memory_center.py`、未改 G0 冻结值、未 `git add/commit`。

## 1. 文件清单

### 新增
| 文件 | 说明 |
|---|---|
| `tests/test_memory_interactions.py` | 6 组共 8 个真实服务 + 真实控件测试（授权/落库/三选一/继承预显与 lineage/详情定位/自动记录可见性） |
| `artifacts/acceptance/memory/screenshot_memory_interactions.py` | M2 截图脚本（真实控件 + 真实数据，临时数据目录） |
| `artifacts/acceptance/memory/screenshot-log-m2.txt` | 截图脚本原始运行日志 |
| `artifacts/acceptance/memory/pytest-m2.txt` | 全量 pytest 原始输出 |
| `artifacts/acceptance/memory/M2-REPORT.md` | 本报告 |

### 修改（仅增量追加，未 revert/checkout 在途 hunk）
| 文件 | 改动 |
|---|---|
| `src/agent_workbench/ui/components.py` | Composer 新增记忆状态芯片、弹出面板、上下文注入与信号 |
| `src/agent_workbench/ui/main_window_v2.py` | 记忆上下文组装与注入、授权/继承/中心/设置槽、三选一删除流程、中心空间定位 |
| `src/agent_workbench/ui/focus_window_v2.py` | 同构记忆上下文、授权/继承槽、设置入口、closeEvent 断开记忆信号 |
| `src/agent_workbench/ui/topology_v2.py` | 详情侧栏「记忆」区块：会话/工作组/项目三行 + 定位信号 |

### 未改动（硬约束核对）
- `src/agent_workbench/ui/memory_center.py`：未编辑；授权/继承对话框均 `import` 复用 M1 实现。
- `application/`、`storage/`、`runtime/`、`migrations/`：未改。
- 未新增第三方依赖；未执行 `git add` / `git commit`。

## 2. 控件 / 信号 / 入口说明

### 2.1 Composer 记忆状态控件（`components.py`）
- 芯片 `memory_btn`：位于工具栏「项目」按钮旁；未授权琥珀色「记忆 · 读取未授权」，已授权绿色「记忆 · 已授权」。
- 上下文注入：`set_memory_context(*, session_id, space_id, space_kind, space_name, auto_record, authorized, grants, entry_count, last_updated)`；Composer 不直接依赖 AppService，数据由窗口层组装。
- 面板（`rebuild_memory_menu()` / `show_memory_menu(pos)`）展示：空间类型与名称、自动记录开/关、条目数与最近更新、授权状态摘要；未授权状态行固定文案「正在记录记忆，历史记忆读取未授权」。
- 面板入口：「授权读取…」（单次/限时/持续子菜单）、「继承 / 转移 / 合并…」、「查看记忆中心」、「打开设置」。
- 信号：
  - `memory_status_clicked(str)`：session_id，面板展开请求。
  - `memory_grant_requested(str, str, str)`：session_id, space_id, mode（once/timed/persistent）。
  - `memory_inherit_requested(str, str)`：session_id, space_id。
  - `memory_center_requested(str)`：session_id。
  - `memory_settings_requested()`。
- 授权摘要：取最近一条有效 read grant；持续 →「持续有效」，单次 →「用后即失效」，限时 →「限时 · MM-DD HH:MM」。

### 2.2 窗口层接线（`main_window_v2.py`）
- `_memory_context_for(session)`：`memory_settings()` 取自动记录开关；`ensure_memory_space("session")`；`list_memory_entries` 取条目数/最近更新；`list_memory_grants` 取回后本地按 `permission == "read"` 过滤（服务层签名无 permission 形参，未改后端）；`memory_authorized` 取授权态。
- `_on_memory_grant_requested`：复用 M1 `GrantDialog`（按信号 mode 预选），`grant_memory_access(...)` 落库后刷新 Composer 与记忆中心。
- `_on_memory_inherit_requested`：复用 M1 `InheritDialog`，`inherit_memory_entries(...)` 后弹结果摘要（新增/跳过/转移），刷新记忆中心与 Composer。
- `open_memory_center(*, space_id, kind)`：切到记忆中心页，并把对应面板选中空间后 `refresh()`。
- `FocusWindowV2` 同构实现；`open_memory_center` 信号回传主窗口定位；`closeEvent` 断开记忆槽。

### 2.3 详情记忆入口（`topology_v2.py`）
- 侧栏「记忆」区块，信号 `memory_space_requested(str, str)`（space_id, kind）。
- 会话记忆行：条目数、参与会话数、最近更新。
- 工作组记忆行：成员数、成员读权数（本地按 read 权限过滤）、条目数、最近更新；点击定位工作组面板。
- 项目记忆行：条目数、参与会话数、最近更新；固定说明「项目空间以 owner_id 绑定，迁移工作目录后仍关联，不随文件路径变化」。
- 协作关系（拓扑边）无独立记忆空间，面板标注说明，未造假实体。

### 2.4 删除会话三选一（`main_window_v2.py`）
- 选项：
  1. 「删除并保留记忆」（`keep`，默认，保留旧按钮文案以兼容既有验收）。
  2. 「只删除本会话专属记忆」（`purge_session_only`）：删除会话空间条目与本会话授权，项目/工作组共享保留。
  3. 「删除本会话记忆并归档」（`purge_all`）：在前者基础上归档会话空间，共享记忆仍保留。
- 破坏性选项弹出二次确认；确认后 `delete_session(session_id, memory_mode=...)`；完成后刷新会话列表与记忆中心。
- 对话框说明差异与不可逆点；共享记忆、外部历史、登录账号始终保留。

### 2.5 继承 / 迁移（复用 M1 对话框）
- 入口：Composer 记忆面板「继承 / 转移 / 合并…」；记忆中心项目/工作组面板 M1 既有批量入口保留。
- 复用 `InheritDialog`：来源/目标空间、条目全选/勾选、方式 inherit/transfer/merge；提交前预显「将 N 条合并到目标空间；预计跳过 M 条同内容条目」。
- 提交后结果摘要：新增 copied / 跳过 skipped / 转移 transferred；merge 同内容跳过；lineage 保留（目标条目 `lineage_id` 指向源条目）。

## 3. 测试结果

`pytest -q` 全量：**200 passed, 1 skipped, 0 failed**（原始输出见 `pytest-m2.txt`，用时约 2 分 07 秒）。

`tests/test_memory_interactions.py` 8 个用例：
1. 未授权文案「正在记录记忆，历史记忆读取未授权」；授权后芯片已授权并显示有效期摘要。
2. 面板授权动作 → 服务层 grant 落库、`memory_authorized` 变真、芯片刷新。
3. 三选一参数化：`keep` / `purge_session_only` / `purge_all` 分别断言会话空间条目、项目共享条目、授权与空间归档状态差异。
4. 继承预显：3 条含 1 条同内容 → 预显写入 2 跳过 1；提交后目标条目数正确、lineage 存在。
5. 拓扑详情入口存在；点击发出定位信号；`open_memory_center` 选中对应面板与空间。
6. `record_turn_memory` 后 Composer 面板显示条目数与最近更新时间。

Mock 边界：仅 `GrantDialog` 桩避免模态弹窗；服务层、仓储、控件均为真实实现。

## 4. 截图清单（`artifacts/acceptance/memory/screenshots/`）

| 文件 | 场景 | 主题 |
|---|---|---|
| `08-composer-memory-unauthorized.png` | 未授权态芯片 + 面板（条目 0、未授权文案、授权/继承/中心/设置入口） | 深色 |
| `09-composer-memory-authorized.png` | 已授权态芯片 + 面板（限时有效期、条目 3、最近更新） | 浅色 |
| `10-delete-session-choice.png` | 删除会话三选一对话框（差异说明 + 三个记忆选项 + 取消） | 浅色 |
| `11-inherit-preview.png` | 继承/合并预显：3 条预计跳过 1 条同内容，条目勾选列表 | 浅色 |
| `12-workgroup-memory-entry.png` | 拓扑详情记忆入口：会话/工作组/项目三行，成员/读权/参与数与 owner_id 绑定说明 | 浅色 |

## 5. 已实现 / 未实现

### 已实现
- Composer 记忆芯片、状态面板、上下文注入、四类信号与窗口层真实服务接线。
- 授权（单次/限时/持续）落库与芯片刷新；继承/转移/合并复用 M1 对话框，预显 + 结果摘要 + lineage。
- 拓扑详情会话/工作组/项目记忆入口与中心定位；项目 owner_id 绑定说明；成员数/读权数/参与会话数/条目数/最近更新。
- 删除会话三选一 + 二次确认 + 列表/记忆中心刷新。
- 6 组真实服务测试；5 张真实数据截图；全量回归 0 failed。

### 未实现 / 边界说明（UI 已如实标注，未造假）
- 现有 UI 不存在独立的「项目实体详情页 / 工作组实体详情页」：拓扑仅承载会话节点与协作边；项目/工作组记忆入口挂在拓扑会话节点详情侧栏，工作组归档入口沿用记忆中心工作组面板 M1 既有归档按钮（点击「查看」进入）。
- 继承预显的「源条目是否软删、是否保留 lineage」由三种方式（inherit 保留源条目并留 lineage / transfer 软删源条目 / merge 同内容跳过）在 M1 对话框方式标签中表达；M2 未改动 `memory_center.py`，未在预显文案中新增软删/lineage 两行明细。
- 记忆相关事件目前无专门事件总线推送；操作后由窗口层主动刷新页面与 Composer 上下文（与 M1 一致）。
- Agent 侧未挂载记忆工具；本批仅做 UI 状态与授权/迁移交互，未改动注入策略。
