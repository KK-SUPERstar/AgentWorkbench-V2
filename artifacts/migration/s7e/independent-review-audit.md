# Flutter 迁移项目 · 只读验收复核 Findings（截图目视 / 文档一致性 / 依赖安全 / 回滚点）

- 复核角色：独立验收复核员（只读审计一路）
- 复核环境：Windows 机器 `PC-20241230CYSW`，仓库 `G:\AgentWorkbench`
- 分支：`feature/flutter-migration`；HEAD：`c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`（短 sha `c81dc5b`）
- 复核方式：亲自打开文件 / 亲自执行只读命令；未运行 `flutter build`、`pytest`，未执行任何 git 写操作，未删除/修改任何文件。
- git 路径：`C:\Program Files\Git\cmd\git.exe`（仅 rev-parse / show / log / tag -l / cat-file / bundle verify / status / rev-list 等只读命令）。
- 复核时间基准：2026-11-30（本地）。

---

## A. 截图目视核验

### A.1 主截图 `G:\AgentWorkbench\artifacts\migration\s7b3\capture\printwindow.png`

- 文件事实：61,489 B，修改时间 2026/12/1 6:31:46；同目录另有 `printwindow.bmp` 5,184,054 B、`page0.png` 73,307 B。
- 目视结论：**真实渲染的 Flutter 桌面聊天界面**，深色主题，窗口标题栏为 `AgentWorkbench`，左下角状态栏标注 `本地 Runtime · Flutter 外壳`。**不是**空白页 / 纯色页 / 报错页 / 骨架屏。

逐条核对：

| 要求元素 | 目视结果 | 证据（截图中实际看到的内容） |
|---|---|---|
| (1) 左侧会话侧栏（有会话列表项，不是空壳） | **PASS，可见** | 顶部 `会话 1` 标题 + `配置库` 入口；搜索框 `搜索会话`；过滤页签 `全部 / 运行中 / 需关注`；列表内有 1 个真实会话项：`Markdown check`，副标题 `Acceptance · 刚刚`，右侧 `API` 路由徽标；最左侧为窄图标导航栏（工作台/拓扑/任务/监督/记忆/设置等图标）。 |
| (2) Agent 气泡内含 标题 | **PASS，可见** | Agent 气泡内首行粗体大字标题 `渲染验收`。 |
| (2) Agent 气泡内含 加粗文本 | **PASS，可见** | 正文 `本段包含 加粗、斜体 与 行内代码` 中，`加粗` 为加粗、`斜体` 为斜体样式。 |
| (2) Agent 气泡内含 有序/无序列表 | **PASS，可见（无序列表）** | 两条项目符号：`列表项一`、`列表项二`。未看到有序（编号）列表。 |
| (2) Agent 气泡内含 代码块 | **PASS，可见** | 围栏代码块：`def hello(name: str) -> str:` / `return f"hi {name}"`，深色块底。 |
| 附加 Markdown 元素（顺带记录） | 可见 | 引用块 `引用块：迁移到 Flutter 后仍需保留 Markdown 能力。`；行内代码样式；右侧用户气泡 `你 刚刚 / 用 Markdown 回一段示例`。 |
| (3) 底部输入区（输入框 + 发送按钮） | **PASS，可见** | 状态条 `空闲 / idle`；输入框占位文本 `输入消息（本地工具需先绑定工作目录）`；右侧蓝色 `发送` 按钮；下方 chips `未绑定目录 / 只读 / 记忆未授权`；底部提示 `Enter 发送 · Shift+Enter 换行`。 |

- 同目录 `page0.png`（73,307 B）为同一界面的内部渲染读回（无窗口边框），内容与 `printwindow.png` 一致，亦为真实界面。

### A.2 辅助截图（s7e/s4、s7e/s5）

| 文件（绝对路径） | 大小 | 目视结论 |
|---|---|---|
| `G:\AgentWorkbench\artifacts\migration\s7e\s4\capture\page0.png` | 36,200 B | **真实页面**：空状态界面，侧栏 `暂无会话`、主区 `选择一个会话`（含图标与说明文字），顶栏 `本地·已连接 / WS 已连接`。属真实空态，非空白/报错/骨架屏。 |
| `G:\AgentWorkbench\artifacts\migration\s7e\s4\capture\page3.png` | 72,959 B | **真实页面**：监督页。侧栏 4 个会话项（S4 gamma / S4 beta / 监督·S4 supervisor / S4 alpha，均带 API 徽标）；主区监督器列表、`S4 supervisor` 详情（模式 remind、自动暂停 否、目标会话、监督摘要 Markdown、任务/Agent 状态条目）、告警流 `暂无告警`。 |
| `G:\AgentWorkbench\artifacts\migration\s7e\s5\capture\model\page0.png` | 81,154 B | **真实页面/对话框**：模型管理弹窗，左侧 `S5 Fake` 卡片（fake-s5 / openai / 启用），右侧详情（模型 ID、供应商、Base URL、上下文窗口 32000、最大输出 4096、超时 60.0、凭证掩码），按钮 `编辑 / 探测 / 停用 / 删除`。 |
| `G:\AgentWorkbench\artifacts\migration\s7e\s5\capture\new_session\page0.png` | 90,225 B | **真实对话框**：新建会话弹窗，左侧四条路线卡片（API Agent / Web Agent / Native Agent / A2A Agent·保留），右侧表单（会话名称、Agent 配置、模型、工作目录、权限勾选、危险命令、长期记忆/会话隔离、系统提示），底部 `取消 / 创建会话`。 |
| `G:\AgentWorkbench\artifacts\migration\s7e\s5\capture\collaboration\page0.png` | 84,542 B | **真实对话框**：创建协作图弹窗，成员勾选（S5 alpha / S5 beta）、发起/配对会话、模式 中继 Relay、方向 单向、最大投递 20、上限项、初始任务、通信边 `S5 alpha → S5 beta`，底部 `取消 / 启动协作`。 |

**A 节结论：PASS。** 主截图三类要素（侧栏 / 四类 Markdown 元素 / 输入区）均实际可见；辅助 5 张（s4 两张、s5 三张）均为真实渲染页面，未发现空白、纯色、报错页或骨架屏。未看到的元素：主截图气泡内**无有序（编号）列表**（仅无序列表）；不做脑补补充。

---

## B. 文档与事实一致性核对

### B.1 `docs\migration\01-FEATURE-INVENTORY.md`

**复核方法**：亲自逐行解析表格条目（`^\| ID` 开头），按状态分类计数，不只采信文中汇总数。

- 表格条目实测：**共 100 行** = A 段 22（A01–A22）+ B 段 70（B1–B9）+ C 段 8（C1–C8）。
- 状态实测分布：**✅ 69 项 / DEFERRED 1 项 / N/A 0 项 / `—` 30 项**（22 项后端能力 + 8 项日志为 `—`）。
  - B 段实测 70 项：✅ 69 + DEFERRED 1（B8-09）。

| 核对点 | 文中原文（行号） | 实测事实 | 判定 |
|---|---|---|---|
| 汇总统计「69 通过 / 1 DEFERRED / 1 N/A」 | 第 170 行：`- 70 项功能：**69 通过 / 1 DEFERRED（B8-09）/ 1 N/A**，全部可交付项已通过真实桌面验收。` | ✅ 实测 69、DEFERRED 实测 1 一致；但全表**没有任何一行状态为 N/A**（Grep `N/A` 仅命中第 3 行图例与第 170 行汇总）。且 69+1+1=71，与同句「70 项功能」自相矛盾。 | **FAIL（统计对不上 / 汇总含不存在的 N/A 项）** |
| 条目总数 | 第 170 行「70 项功能」；任务口径预期 71 | B 段实测 70 项；含 A/C 全表 100 行。**不存在 71 这一总数**。 | **FAIL（总数口径不一致）** |
| 前端功能计数 | 第 165 行：`- 后端能力 22 项；前端功能 68 项（B1–B9）+ 日志 8 项。` | B 段实测 **70 项**（B1 10 + B2 9 + B3 7 + B4 6 + B5 3 + B6 10 + B7 6 + B8 11 + B9 8）。 | **FAIL（68 ≠ 70）** |
| B8-09 状态标注 | 第 133 行：`B8-09 … | **DEFERRED**（延期交付，ISSUE-022；实现与开关保留、默认禁用）` | 该行确为 DEFERRED；第 171、173 行另写明：实现（`sessionWindowMain`/`SessionWindow`/`agent_workbench/windows` 通道/`AttachedBackendSupervisor`）与开关 `AW_SESSION_WINDOWS` 保留，默认 `supportsSessionWindows=false`，不计入 r11 门槛。 | **PASS** |

补充实测（B8-09 保留实现与默认禁用）：
- `frontend\lib\windows\session_window.dart:21-28`：`sessionWindowsSupported()` 通道调用失败/异常均回落 `false`。
- `frontend\windows\runner\flutter_window.cpp:35-39`：`SessionWindowsEnabled()` 仅当环境变量 `AW_SESSION_WINDOWS=1` 才返回 true，默认禁用。
- 原生文件存在：`frontend\windows\runner\session_window.cpp`（4,131 B）、`session_window.h`（1,576 B）。

### B.2 `docs\migration\MIGRATION-STATE.md`

| 核对点 | 文中原文（行号） | 实测事实 | 判定 |
|---|---|---|---|
| r11 验收范围修订条款 | 第 26 行：`**r11 验收范围修订（2026-12-01，用户决定）**：B8-09 独立会话窗口 因 Flutter Windows 第二引擎间歇 0xC0000005（ISSUE-022，含最小入口复现）正式转为延期交付项，不计入本次 r11 验收门槛；其实现、方法通道与 AW_SESSION_WINDOWS 开关全部保留、默认禁用……除 B8-09 外的 69 项功能……全部通过真实桌面验收后，即可移除旧 GUI。` | 与 `06-ISSUES.md:176` 用户决定一致：延期交付、实现/通道/开关保留、默认禁用、不计入 r11 门槛；「不再投入多引擎排查」见 ISSUE-022 第 176 行。STATE 第 26 行未逐字写「不再排查」，但记录了故障原因并降级为延期项；第 70 行保留未来复验路径（引擎修复或单引擎多 View 后 `AW_SESSION_WINDOWS=1` 复验）。 | **PASS（实质一致；措辞上「不再排查」仅在 ISSUE-022 中明确）** |
| 同文件内旧统计未更新 | 第 52 行：`清单 70 项 **68 ✅ / 1 WIP（B8-09）/ 1 N/A**`；第 62 行：`实际 70 项：33 MIGRATED、23 PARTIAL、13 MISSING、1 N_A` | 当前清单实测为 69 ✅ / 1 DEFERRED / 0 N/A；第 52、62 行的三套计数（68/1/1；33/23/13/1）与现状及第 26、170 行口径均冲突，属**遗留陈旧统计**。 | **FAIL（文档内部统计互相矛盾，未随 S7d/S7e 更新）** |

### B.3 `docs\migration\07-TEST-ACCEPTANCE.md` 证据路径抽查（≥8 条）

复核方式：逐条核对证据脚本/产物是否真实存在，并读取结果 JSON 核对 `ok` 标志与关键计数；日志类核对尾部结论。

| # | 行号 | 证据行引用 | 文件是否存在 | 内容/时间核对 | 判定 |
|---|---|---|---|---|---|
| 1 | 44 | `scripts/acceptance_ui_s7a.py`，5 个 probe，5 张渲染图 | 脚本存在；产物 `artifacts\migration\s7a\s7a_result.json` + 5 张 png | JSON `ok: true`，probe palette/inspector/lang/theme/sidebar 均在 | PASS |
| 2 | 45 | `scripts/acceptance_memory_s7b.py`，15/15 | 脚本存在；`artifacts\migration\s7b\memory_api.json` | JSON `ok: true`，checks 15 项全 true（handshake … entry_gone） | PASS |
| 3 | 46 | `markdown_text_test.dart`（标题/列表/引用/代码块/纯文本），`flutter test` 4/4 | `frontend\test\markdown_text_test.dart` 存在（另一测试 `widget_test.dart`） | `s7e\flutter_test.log` 尾部：4 tests passed（含 markdown heading/list/quote/code blocks） | PASS |
| 4 | 47/48/58 | `scripts/acceptance_ui_s7b.py`，page0/1/4/5 36–65KB | 脚本存在；`s7b\ui_result.json` + 4 张 png | JSON `ok: true`；page0 36,200 B、page1 37,537 B，`ui_exit_code=0`、`backend_removed=true` | PASS |
| 5 | 49 | `acceptance_logs_s6.py` 七类日志 | 脚本存在；`s6\backend_logs_result.json` | `ok: true`，non_empty_categories 含 comm/process/agent/tool/perf/audit | PASS |
| 6 | 50 | `acceptance_ui_s6.py` UI 侧崩溃/共享 trace | 脚本存在；`s6\s6_ui_result.json` | `ok: true`，`ui_ready`、`backend_process_gone`、`backend_json_removed` 均 true | PASS |
| 7 | 52 | `scripts/acceptance_api_s1.py` 18/18 | 脚本存在 | `s7e\regression.json` 第 12 行 `api_s1` ok=true（18 checks） | PASS |
| 8 | 53 | `scripts/acceptance_ui_s5.ps1`，8 对话框，`s5/s5_ui_result.json` | 脚本存在；`s5\s5_ui_result.json` 与 8 个对话框目录 png | JSON `ok: true`，seed 含 model/session/collaboration id | PASS |
| 9 | 55 | `scripts/acceptance_ui_s7c_tray.py`，`s7c/tray_result.json` | 脚本存在；JSON 存在 | `ok: true`；`alive_after_close`、`restored_visible`、`phase2.hint_not_repeated=true`、`backend_removed=true` | PASS |
| 10 | 56 | `scripts/acceptance_ui_s7d_window.py`，`s7d/window_result.json` | 脚本存在；JSON 存在 | 顶层 `ok: true`，`gated.ok: true`，`session_windows: 0`、`window_count: 1`、`ui_exit_code=0`、`backend_removed=true` | PASS（附带瑕疵见下） |
| 11 | 58 | `s7b3_markdown.py`（73,307 B）/ `s7b3_printwindow.py`（BMP 5,184,054 / PNG 61,489） | 脚本 `acceptance_ui_s7b3_markdown.py`、`acceptance_ui_s7b3_printwindow.py` 均存在；两份 result JSON 存在 | `markdown_result.json` png 73,307 B；`printwindow_result.json` bmp 5,184,054 / png 61,489，与磁盘文件字节数一致 | PASS |
| 12 | 36 | `artifacts/migration/s4/s4_ui_result.json` | 存在（另有 `s7e\s4\s4_ui_result.json` 回归副本） | `ok: true`，seed 含 3 个 session id | PASS |
| 13 | 12 | 生命周期层工具 `scripts/acceptance_lifecycle.py` | **全仓 Glob `acceptance_lifecycle*` 0 命中，文件不存在** | — | **FAIL（登记的证据脚本缺失）** |

证据登记中的数字/内容瑕疵：

- **app.so 体积陈旧**：第 57 行记录 `app.so 7,635,928 B（05:11:53）`；而 `s7e\regression.json` 第 11 行与磁盘实物 `frontend\build\windows\app.so`（7,685,080 B，2026/12/1 6:26:32）均为 **7,685,080 B**。07 文档沿用了旧体积。
- **analyze 警告数不实**：`s7e\regression.json` 第 9 行记 `0 error, 0 warning, 49 info`；实测 `s7e\analyze.log`：**0 error、2 warning、49 info（共 51 issues）**。两条 warning 均为 `tasks_page.dart` 未引用声明：`lib\ui\pages\tasks_page.dart:798`（`_ownerName` unused_element）、`:806`（`_percent` unused_element）。
- **ISSUE 编号串号**：第 56 行与 `s7d\window_result.json:19,21` 的报错文案写 `ISSUE-021`；按 `06-ISSUES.md`，ISSUE-021 是闪屏括号编译错误（第 159 行），第二引擎 `0xC0000005` 应为 **ISSUE-022**（第 166 行）。代码注释同样串号：`frontend\lib\windows\session_window.dart:20`、`frontend\windows\runner\flutter_window.cpp:33` 把崩溃记作 ISSUE-021。
- **崩溃复现证据与文案不符（轻微）**：第 56 行称「开关打开时……并记录 `0xC0000005` 复现」；但 `window_result.json` 的 `crash_repro` 为 `second_window_seen=true, crashed=false, reproduced=false`，该产物本身未记录崩溃。崩溃记录依据见 ISSUE-022 文档（5 次复现 3 次崩），不在本 JSON 内。
- `s7e\regression.json` 为**未跟踪文件**（git status `?? artifacts/migration/s7e/regression.json`），其 `head_at_run=81e3e73`，早于当前 HEAD `c81dc5b`。

### B.4 ✅ 功能项代码实现抽查（≥6 项，实测 9 项）

| 清单 ID | 目标文件（文档标注） | 实测行数 | 代码内证据 | 判定 |
|---|---|---|---|---|
| B1-01 左侧导航 6 页 | `frontend\lib\ui\shell.dart` | 859 | 第 33 行 `_pageTitles = ['工作台','拓扑','任务','监督','记忆中心','设置']`；第 761–766 行双语映射 | PASS（真实实现，非桩） |
| B2-02 Markdown 消息 | `frontend\lib\ui\workbench\markdown_text.dart` | 233 | 第 9 行 `class MarkdownText extends StatelessWidget`；测试覆盖标题/列表/引用/代码块 | PASS |
| B2-04 工具调用卡 | `frontend\lib\ui\workbench\tool_card.dart` | 107 | 第 8 行 `class ToolCard`；第 53–55 行 durationMs；第 70–71 行 参数/输出/错误块 | PASS |
| B2-05 错误卡 | `frontend\lib\ui\workbench\error_card.dart` | 268 | 实体组件文件，非空壳 | PASS |
| B3-01 拓扑节点绘制 | `frontend\lib\ui\topology\topology_canvas.dart` | 360 | 画布实现文件 | PASS |
| B5-01 监督器列表+告警+摘要 | `frontend\lib\ui\pages\supervision_page.dart` | 694 | 第 57 行 `GET /supervisors`、第 58 行 `/supervisors/alerts/all`、第 82 行 `/supervisors/$id/digest`、第 112/138 行 POST/PATCH | PASS |
| B6-01 记忆五 Tab | `frontend\lib\ui\pages\memory_page.dart` | 1,529 | 第 397–407 行 `TabBar` 五个 Tab：空间浏览/归档/授权/审计/设置；第 414–418 行对应 `TabBarView` | PASS |
| B8-01 新建会话四路线 | `frontend\lib\ui\dialogs\new_session_dialog.dart` | 397 | 第 169 行起路线卡片 `pydantic_ai(API Agent)`；含 `web_playwright`、`codex`；第 80 行 `a2a` 路线守卫保留 | PASS |
| B1-07 托盘自研 | `frontend\windows\runner\tray_icon.cpp` | 177 | 第 84 行 `Shell_NotifyIconW(NIM_ADD…)`、第 92 行 NIM_DELETE、第 96 行 `ShowBalloonOnce()`、第 108 行 NIM_MODIFY | PASS |

- 全 `frontend\lib` 扫描 `UnimplementedError|TODO|FIXME|stub|占位|placeholder`：仅 1 处命中——`ui\dialogs\accounts_dialog.dart:354` 的界面文案「原生路线会话绑定占位模型，不会与 API 路线混用」，是提示文本，非桩代码。未发现只有桩实现却标 ✅ 的项。

**B 节结论：部分 FAIL。** 主流程证据链与抽查的 ✅ 实现基本属实；但存在清单统计口径错误（N/A 项不存在、68/70 项数不符）、STATE 内陈旧统计互相矛盾、1 个登记脚本缺失、app.so 体积与 analyze warning 数陈旧、ISSUE 编号串号。未发现「有 ✅ 标记但代码完全无实现」的夸大项。

---

## C. 移除旧 PySide6 GUI 前的依赖安全审计（只读）

### C.1 `src\agent_workbench\ui\` 枚举

- `.py` 文件数：**27 个**（含 `__init__.py` 0 行）；总代码行：**13,312 行**。
- 明细（文件名 : 行数）：

| 文件 | 行数 | 文件 | 行数 |
|---|---|---|---|
| `__init__.py` | 0 | `memory_center.py` | 1,566 |
| `agent_config_dialog.py` | 300 | `memory_dialog.py` | 176 |
| `bridge.py` | 51 | `pages_v2.py` | 705 |
| `codex_account_dialog.py` | 238 | `session_memory_archive.py` | 65 |
| `collaboration_builder_dialog.py` | 190 | `session_window.py` | 477 |
| `collaboration_dialog.py` | 237 | `subscription_dialog.py` | 227 |
| `components.py` | 2,031 | `supervisor_dialog.py` | 266 |
| `design.py` | 377 | `task_dialogs.py` | 447 |
| `dialogs.py` | 389 | `theme.py` | 155 |
| `dialogs_v2.py` | 758 | `topology_v2.py` | 1,001 |
| `execution_status_bar.py` | 570 | `web_account_dialog.py` | 305 |
| `focus_window_v2.py` | 614 | `icons.py` | 74 |
| `i18n.py` | 69 | `main_window.py` | 628 |
| `main_window_v2.py` | 1,396 | | |

- 口径备注：`MIGRATION-STATE.md:33` 写「28 个文件、13,312 行」；行数一致，**文件数实测 27**（该目录无其他非 `.py` 源文件，仅 `__pycache__` 内 `.pyc`）。

### C.2 入口文件与依赖声明逐条核对

**`src\agent_workbench\app.py`**（旧 GUI 进程入口）：

| 行号 | 引用 |
|---|---|
| 14 | `from PySide6.QtCore import Qt` |
| 15 | `from PySide6.QtGui import QColor, QFont, QPainter, QPixmap` |
| 16 | `from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen` |
| 17 | `from qasync import QEventLoop` |
| 19 | `from agent_workbench.ui.design import install_theme` |
| 125 | 函数内惰性导入 `from agent_workbench.ui.bridge import UiBridge` |
| 126 | 函数内惰性导入 `from agent_workbench.ui.main_window_v2 import MainWindowV2` |

**`src\agent_workbench\__main__.py`**：

| 行号 | 引用 |
|---|---|
| 1 | `from agent_workbench.app import main`（间接经由 app.py 拉入 Qt，自身无直接 Qt import） |

**`pyproject.toml`**：

| 行号 | 内容 |
|---|---|
| 13 | 核心依赖 `"PySide6==6.12.0"` |
| 14 | 核心依赖 `"qasync==0.28.0"` |
| 22–27 | 可选依赖组 `dev`：pytest / pytest-asyncio / pyinstaller（**无 Qt**） |
| 28–30 | 可选依赖组 `web-p0`：playwright（**无 Qt**） |
| 32–33 | `[project.scripts]`：`agent-workbench = "agent_workbench.app:main"`（**入口仍指向旧 GUI**） |

**`requirements.lock`**（锁定文件补充）：

- 第 30 行 `PySide6==6.12.0`；31 `PySide6_Addons==6.12.0`；32 `PySide6_Essentials==6.12.0`；33 `PySide6_Pdf==6.12.0.140`；34 `PySide6_WebEngine==6.12.0.140`；37 `qasync==0.28.0`；40 `shiboken6==6.12.0`。
- `pyproject.toml` 未直接声明 shiboken6，随 PySide6 传递引入。

### C.3 tests 下 Qt 相关测试文件（实测 11 个，与预期一致）

1. `tests\test_chat_scroll.py`
2. `tests\test_composer_stop.py`
3. `tests\test_error_card_integration.py`
4. `tests\test_error_card_ui.py`
5. `tests\test_execution_status_bar.py`
6. `tests\test_memory_acceptance.py`
7. `tests\test_memory_center_ui.py`
8. `tests\test_memory_interactions.py`
9. `tests\test_new_agent_dialog_routes.py`
10. `tests\test_session_deletion.py`
11. `tests\test_workspace_ui.py`

- tests 目录共 41 个 `.py`；其余用例仅 import `application.service` 等后端模块，不触 Qt。

### C.4 全仓 `src\` Qt 依赖 grep（核心证明）

执行命令（PowerShell）：

```powershell
Get-ChildItem 'G:\AgentWorkbench\src' -Recurse -File -Filter *.py |
  Where-Object { $_.FullName -notmatch '\\ui\\' -and $_.Name -ne 'app.py' } |
  Select-String -Pattern 'PySide6|qasync|shiboken|agent_workbench\.ui'
```

- 全量命中（含 ui/ 与 app.py）：**161 处**，分布于 `app.py` 与 `ui\*.py`。
- 排除 `src\agent_workbench\ui\` 与 `app.py`、`__main__.py` 后：**命中数 0**。
- 覆盖的后端/传输模块目录：`api\`、`application\`、`adapters\`、`domain\`、`messaging\`、`providers\`、`runtime\`、`security\`、`storage\`、`tools\`、`utils\`——**均无 PySide6 / qasync / shiboken / agent_workbench.ui 引用**。
- 旁证：`src\agent_workbench\server.py:5` 为 `from agent_workbench.api.server import main`，FastAPI 入口不触 Qt。

**判定：C.4 PASS**。未发现任何核心模块（非 ui/、非 app.py、非 __main__.py）import Qt 或旧 UI 包。

### C.6 动态反射 / 间接入口排查

- `src\` 全仓扫描 `import_module|__import__|entry_points|importlib`：**0 处命中**，不存在字符串反射动态加载旧 UI 的路径。
- 现存入口/打包面（移除旧 GUI 时需同步处理）：
  - `pyproject.toml:33` `[project.scripts] agent-workbench = agent_workbench.app:main`。
  - `packaging\AgentWorkbench.spec:28` PyInstaller `Analysis([…/agent_workbench/app.py])`，打包入口即旧 GUI。
  - `start-gui.cmd`：`.venv\Scripts\pythonw.exe -m agent_workbench` → `__main__.py` → `app.main`。
- 仓库内其他 Qt 引用（非运行时后端，属遗留验收/校验脚本，移除 GUI 时应一并评估）：
  - `scripts\acceptance_p1_ui.py:17-18,25-26,113`：直接 `PySide6.QtWidgets` / `qasync` / `agent_workbench.ui.main_window.MainWindow`。
  - `scripts\p0_verify.py:61,71-75`：依赖与模块名校验清单中列出 `PySide6`、`qasync`、`agent_workbench.app`、`agent_workbench.ui.main_window`。

**C 节结论：PASS（后端无 Qt 耦合）**。旧 GUI 的 Qt 依赖被封闭在 `ui/`、`app.py`、`__main__.py`（间接）三处；核心后端/API/Runtime/调度/存储/工具链零 Qt import，未发现反射间接依赖。注意：PySide6/qasync 目前仍在 **核心 dependencies**（非可选组），打包入口与 `start-gui.cmd` 仍指向旧 GUI——这些是移除阶段要改的点，本路只记录、不下「已移除」结论。

---

## D. 回滚点核查

### D.1 备份标签 `backup/pre-flutter-migration`

- 标签存在；`git cat-file -t` = `commit`（**轻量标签**，非 annotated）。
- 指向提交：`0a2d644fe958cea5eb685d80fac25b0fbda9524c`（短 `0a2d644`）。
- 提交时间：`2026-12-01 00:18:15 +0800`；作者 `KK-SUPERstar`；提交说明 `docs(harness): freeze H1 state with progress record and unfinished-restyle patch`。
- 与 `MIGRATION-STATE.md:30` 记录的「迁移前 HEAD `0a2d644`（分支 main）」一致。

### D.2 Bundle 文件

- 路径：`G:\AgentWorkbench\.snapshots\pre-flutter-migration.bundle`
- 大小：**15,833,234 B（约 15.1 MiB）**；修改时间 `2026/12/1 0:23:31`（STATE 第 31 行记「16MB」，口径近似）。
- `git bundle verify` 结果：`G:/AgentWorkbench/.snapshots/pre-flutter-migration.bundle is okay`；`The bundle records a complete history.`；哈希算法 sha1。
- Bundle 包含 6 个 refs：

| Ref | Commit |
|---|---|
| `refs/heads/dumate/dumate` | `ff25997fe67e17767e170ecaa470a155b92ae100` |
| `refs/heads/feature/flutter-migration` | `0a2d644fe958cea5eb685d80fac25b0fbda9524c` |
| `refs/heads/main` | `0a2d644fe958cea5eb685d80fac25b0fbda9524c` |
| `refs/remotes/origin/main` | `3151ef60b31ff9f02e61767f12a9be2a1d6e3af5` |
| `refs/tags/backup/pre-flutter-migration` | `0a2d644fe958cea5eb685d80fac25b0fbda9524c` |
| `HEAD` | `0a2d644fe958cea5eb685d80fac25b0fbda9524c` |

- 同目录另有历史快照 `pre-ui-v2-20261130-064125.zip`（3,069,400 B，2026/11/30 6:41:28）。

### D.3 移除前 HEAD 与工作区状态

- 分支：`feature/flutter-migration`
- HEAD 完整 sha：`c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`
- 工作区（`git status --porcelain`）：
  - 已修改跟踪文件：**无**
  - 未跟踪文件：**1 个** — `artifacts/migration/s7e/regression.json`
- 标签与 HEAD 距离：`backup/pre-flutter-migration...HEAD` 左右计数 `0 / 20`，即 HEAD 在标签之后 **20 个提交**；bundle/标签均停在 `0a2d644`。
- 远端：仅 `origin https://github.com/KK-SUPERstar/AgentWorkbench.git`；本地分支 `feature/flutter-migration` **无对应远端跟踪分支**（`branch -a` 仅见 `remotes/origin/main`），20 个迁移提交目前只存于本地。

### D.4 可恢复性判断

- **能恢复到迁移前基线**：标签与 bundle 均完整覆盖 `0a2d644` 的全部历史，仓库损坏时可 `git clone <bundle>` 重建旧 GUI 完整基线（08-ROLLBACK.md §2.1 流程可行）。
- **不能仅凭该 bundle/tag 恢复到当前状态 `c81dc5b`**：
  1. bundle 的 `HEAD`/各分支 ref 均为 `0a2d644`，**不含**标签之后的 20 个迁移提交，也不含当前 `c81dc5b`；
  2. `feature/flutter-migration` 未推远端，本地引用一旦丢失，bundle 无法补齐这 20 个提交；
  3. 未跟踪文件 `artifacts/migration/s7e/regression.json` 不在 git 也不在 bundle；
  4. 08-ROLLBACK.md §1 登记的 `feature/flutter-migration@b2c6075`（S7 暂缓点）虽在本地历史中可查（`cat-file -t b2c6075` = commit），但同样不在 bundle 内。
- **结论 / 建议（只读判断，不代执行）**：现有回滚点只保证「退回迁移前」，不保证「退回移除旧 GUI 之前的当前 HEAD」。在执行旧 GUI 移除提交之前，应补做：① 对 `c81dc5b`（或移除前新 HEAD）打新标签并生成新 bundle；② 将 `feature/flutter-migration` 推送到远端；③ 归档未跟踪的验收产物。否则移除旧 GUI 后若本地历史丢失，只能回到 `0a2d644`，S1–S7e 的迁移工作无法从备份重建。

**D 节结论：部分 PASS。** 既有标签存在、bundle verify 通过且历史完整，但回滚点时点早于当前 HEAD，不足以恢复当前状态；当前工作区基本干净（仅 1 个未跟踪产物文件）。

---

## 汇总

### 各节判定

| 节 | 判定 | 阻塞项 / 主要问题 |
|---|---|---|
| A 截图目视 | **PASS** | 主截图三类要素齐全；辅助 5 张均为真实页面。主截图无编号列表（仅无序列表）。 |
| B 文档一致性 | **部分 FAIL** | ① 清单「1 N/A」无对应条目，总数 71/70/68 三处口径互不一致；② STATE 第 52/62 行陈旧统计与现状冲突；③ `acceptance_lifecycle.py` 登记但不存在；④ app.so 体积、analyze warning 数陈旧；⑤ ISSUE-021/022 编号在代码注释、探针 JSON 与文档间串号。 |
| C 依赖安全 | **PASS** | 后端/API/Runtime/存储/工具链 0 Qt 引用；Qt 封闭在 `ui/`+`app.py`+`__main__.py`；无反射间接依赖。移除阶段需同步改：核心依赖中的 PySide6/qasync、`[project.scripts]`、PyInstaller spec 入口、`start-gui.cmd`、遗留 `acceptance_p1_ui.py`/`p0_verify.py`。 |
| D 回滚点 | **部分 PASS** | 标签/bundle 可回退到迁移前 `0a2d644`；但不含当前 HEAD `c81dc5b` 之后 20 个提交，分支未推远端，1 个未跟踪产物未备份。移除旧 GUI 前应补打新标签/bundle 并推送分支。 |

### 发现的夸大 / 对不上条目（明细）

1. `01-FEATURE-INVENTORY.md:170` —「1 N/A」无对应表格行；69+1+1=71 与「70 项」矛盾。
2. `01-FEATURE-INVENTORY.md:165` —「前端功能 68 项」，实测 B 段 70 项。
3. `MIGRATION-STATE.md:52` —「68 ✅ / 1 WIP / 1 N/A」与现状 69 ✅ / 1 DEFERRED / 0 N/A 冲突。
4. `MIGRATION-STATE.md:62` —「33 MIGRATED / 23 PARTIAL / 13 MISSING / 1 N_A」与现行清单口径不符。
5. `07-TEST-ACCEPTANCE.md:12` — 引用 `scripts/acceptance_lifecycle.py`，文件不存在。
6. `07-TEST-ACCEPTANCE.md:57` — app.so 7,635,928 B 为旧值；实物/回归记录为 7,685,080 B。
7. `s7e\regression.json:9` —「0 warning」不实，`analyze.log` 实测 2 条 warning（`tasks_page.dart:798`、`:806`）。
8. 编号串号：`session_window.dart:20`、`flutter_window.cpp:33`、`window_result.json:19/21` 把第二引擎崩溃记为 ISSUE-021，应为 ISSUE-022。
9. `07-TEST-ACCEPTANCE.md:56` —「记录 0xC0000005 复现」与 `window_result.json` `crash_repro.reproduced=false` 不符（复现证据在 ISSUE-022 文档，不在该产物）。
10. `MIGRATION-STATE.md:33` —「28 个文件」实测 27 个 `.py`（13,312 行数一致）。
