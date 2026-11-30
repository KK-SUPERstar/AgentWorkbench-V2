# S7e 独立验收复核报告（旧 GUI 移除前置复核）

- 复核性质：独立验收复核（不复用主 Agent 结论，关键项由复核方亲自重跑/亲自目视）
- 复核时间：2026-12-01（本地）
- 环境：Windows 机器 `PC-20241230CYSW`；仓库 `G:\AgentWorkbench`
- 分支：`feature/flutter-migration`
- 复核对象 HEAD：`c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`（`c81dc5b`，提交时间 2026-12-01 06:37:27 +0800）
- 复核边界：全程只读。未修改源码/文档，未执行 git 写操作（add/commit/tag/checkout），未删除任何文件；仅在临时目录与复核方 artifacts 目录生成测试产物。未运行 `flutter test`（不在本轮判据内）；未主动触发 B8-09 打开开关的崩溃路径。
- 证据来源：
  - 实测复核 findings：`C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQGjavmO\artifacts\s7e_recheck_findings.md`（副本：`artifacts\migration\s7e\independent-review-rerun.md`）
  - 只读审计 findings：`C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQGjaXTA\artifacts\flutter-migration-readonly-audit-findings.md`（副本：`artifacts\migration\s7e\independent-review-audit.md`）

---

## 0. 结论总览

| # | 判据 | 结论 | 关键事实 |
|---|---|---|---|
| 1 | 亲自重跑 pytest / analyze / build / 桌面脚本 | **PASS** | pytest 330 passed/1 skipped；analyze 0 error/0 warning（49 info）；build 退出码 0；printwindow 三个断言全 true |
| 2 | 截图必须为真实界面 | **PASS** | 复核方亲自目视：侧栏会话 + 气泡标题/加粗/列表/引用/代码块 + 底部输入区齐全 |
| 3 | 文档与事实一致 | **FAIL（部分）** | 10 处统计/证据登记与实际不符，含「1 N/A」条目不存在、STATE 内陈旧统计自相矛盾、登记脚本缺失 |
| 4 | 移除前依赖安全审计 | **PASS** | 后端/API/Runtime/调度/存储/工具链对 Qt 命中 **0**；无反射间接依赖 |
| 5 | 回滚点 | **FAIL（部分）** | 标签与 bundle 均可 verify，但只覆盖迁移前 `0a2d644`，落后当前 HEAD **20 个提交**，分支未推远端 |
| 6 | 逐项结论与放行判断 | — | **暂不放行**：代码层前置条件已满足，但第 3、5 项存在必须先补齐的门槛 |

### 是否允许进入旧 GUI 移除

**本轮结论：不允许直接进入移除；补齐下列 2 个门槛后即放行（无需再全量复核）。**

- **门槛 A（必做，安全类）**：对移除前 HEAD（`c81dc5b`）补打标签并生成新 bundle（或推送 `feature/flutter-migration` 到远端），使回滚点覆盖当前 20 个迁移提交。现仅有 `0a2d644` 的备份，一旦本地历史丢失，只能回到迁移前基线，S1–S7e 的工作无法从备份重建。
- **门槛 B（必做，文档类）**：修正第 3 项列出的 10 处统计/证据登记不符（清单 N/A 口径、STATE 陈旧统计、缺失脚本引用、app.so 体积、ISSUE 编号串号等）。

代码安全性本身不构成阻塞：第 4 项已证明旧 GUI 的 Qt 依赖封闭在 `ui/`、`app.py`、`__main__.py` 三处，核心业务零 Qt 引用（判据要求的「发现核心模块依赖 Qt 则 FAIL」未触发）。

---

## 1. 亲自重跑（判据 1）—— PASS

复核方在与主 Agent 相同的命令口径下重跑，关键数字如下。

| 项目 | 退出码 | 关键数字 | 产物/证据 | 判定 |
|---|---|---|---|---|
| 全量 pytest | 0 | **330 passed / 1 skipped**，0 failed / 0 error / 0 xfail，217.64s | `s_000vQGjavmO\artifacts\s7e_recheck_pytest.log` | PASS |
| `flutter analyze` | 1 | **49 issues = 0 error / 0 warning / 49 info**，2.5s | `s7e_recheck_analyze.log` | PASS（见下说明） |
| `flutter build windows --release` | 0 | `√ Built`；exe `frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe`（148,992 B）；`app.so` 7,685,080 B | `s7e_recheck_build.log` | PASS |
| `scripts\acceptance_ui_s7b3_printwindow.py` | 0 | **sessions_loaded=true / ui_exit_code=0 / backend_removed=true**；PNG 61,917 B | `artifacts\migration\s7b3\printwindow_result.json`、`s7e_recheck_printwindow.log` | PASS |

关于 analyze 的口径：`flutter analyze` 只要存在任何 issue（含 info 级 lint）即返回非 0。本 HEAD 的 49 条**全部是 info 级**（多数为 `material.dart` 弃用提示），无 error、无 warning，故按「无 error/无 warning」判定 PASS；若按字面「0 issue」口径则应记为 FAIL。复核方已亲自复跑一次确认：`49 issues found`，`0 warning / 0 error / 49 info`，与重跑结果一致。

build 新鲜度：本次为增量「up-to-date」构建，MSBuild 判定产物最新，exe/app.so 未重新链接（exe 时间戳 05:51:02、app.so 06:26:32）。复核方对 `app.so` 做了 UTF-16LE 字符串核验，含当前 HEAD 源码文案 `负责人 / 进度 / 预算已阻塞`，证明产物内核与 `c81dc5b` 一致，不是旧产物冒充。

### 一处跨源冲突的裁决（重要）

只读审计曾据 `artifacts\migration\s7e\analyze.log` 报告「2 条 warning（`tasks_page.dart:798 / :806` unused_element），与 regression.json 的 0 warning 不符」。复核方裁决如下：

- `artifacts\migration\s7e\analyze.log` 生成于 **06:19:11**，而修复提交 `c81dc5b` 提交于 **06:37:27**；该文件是**修复前的旧日志**。
- 当前 HEAD 上 `_ownerName` / `_percent` 已被使用（`frontend\lib\ui\tasks_page.dart:425`、`:426`），unused_element 已消除；复核方亲测 0 warning。
- **结论**：「0 error / 0 warning / 49 info」这一陈述在 HEAD 上**属实**；缺陷在于证据包里的 `analyze.log` 未随修复重新落盘，属**证据卫生问题**（保留的日志不支持结论），而非虚报。建议移除前重新生成并覆盖该日志。

---

## 2. 截图目视（判据 2）—— PASS

复核方亲自打开 `G:\AgentWorkbench\artifacts\migration\s7b3\capture\printwindow.png`（61,917 B，2026-12-01 06:49:40，由本次重跑重新生成），确认为**真实渲染的 Flutter 桌面聊天界面**（深色主题，标题栏 `AgentWorkbench`，左下角 `本地 Runtime · Flutter 外壳`），非空白/纯色/报错页/骨架屏。

| 要求元素 | 目视结果 |
|---|---|
| 左侧会话侧栏（非空壳） | 可见：`会话 1`、`配置库`、搜索框「搜索会话」、页签「全部/运行中/需关注」、真实会话项 `Markdown check`（副标题 `Acceptance · 18 分钟前`、`API` 徽标） |
| Agent 气泡含标题 | 可见：粗体大字「渲染验收」 |
| Agent 气泡含加粗文本 | 可见：「加粗」「斜体」呈加粗与斜体样式 |
| Agent 气泡含列表 | 可见：无序列表「列表项一」「列表项二」（**未见有序编号列表**，不作脑补） |
| Agent 气泡含代码块 | 可见：围栏代码块 `def hello(name: str) -> str:` / `return f"hi {name}"`，深色块底 |
| 底部输入区 | 可见：输入框「输入消息（本地工具需先绑定工作目录）」+ 蓝色「发送」按钮 + 状态条「空闲 / idle」+ 提示「Enter 发送 · Shift+Enter 换行」 |

辅助核对（s7e 回归副本）：`s7e\s4\capture\page0.png`（空态）、`page3.png`（监督页）、`s7e\s5\capture\model|new_session|collaboration\page0.png`（三个对话框）均为真实渲染页面，未出现空白或骨架屏。

---

## 3. 文档与事实一致性（判据 3）—— FAIL（部分）

### 3.1 统计口径错误

复核方亲自解析 `docs\migration\01-FEATURE-INVENTORY.md` 表格：B 段功能条目实测 **70 条 = ✅ 69 + DEFERRED 1（B8-09）**；全表 100 行（A 段 22 + B 段 70 + C 段 8），**不存在任何状态为 N/A 的条目**（`N/A` 仅出现在第 3 行图例与第 170 行汇总）。

| # | 位置 | 原文 | 事实 | 判定 |
|---|---|---|---|---|
| 1 | `01-FEATURE-INVENTORY.md:170` | 「70 项功能：**69 通过 / 1 DEFERRED（B8-09）/ 1 N/A**」 | 69+1+1=71，与「70 项」自相矛盾；且 N/A 条目不存在 | FAIL |
| 2 | `01-FEATURE-INVENTORY.md:165` | 「前端功能 68 项（B1–B9）」 | 实测 B 段 70 项 | FAIL |
| 3 | `MIGRATION-STATE.md:52` | 「清单 70 项 **68 ✅ / 1 WIP（B8-09）/ 1 N/A**」 | 现状为 69 ✅ / 1 DEFERRED / 0 N/A，与同文件第 26 行修订条款冲突 | FAIL（陈旧统计） |
| 4 | `MIGRATION-STATE.md:62` | 「实际 70 项：33 MIGRATED、23 PARTIAL、13 MISSING、1 N_A」 | 与现行清单口径不符 | FAIL（陈旧统计） |
| 5 | `MIGRATION-STATE.md:33` | 「28 个文件」 | `src\agent_workbench\ui\` 实测 **27 个 .py**（13,312 行一致） | FAIL（轻微） |

正确写法应为：**70 项功能：69 通过 / 1 DEFERRED（B8-09）**，并删除「1 N/A」。

### 3.2 证据登记与实际不符

| # | 位置 | 原文 | 事实 | 判定 |
|---|---|---|---|---|
| 6 | `07-TEST-ACCEPTANCE.md:12` | 登记 `scripts/acceptance_lifecycle.py` | 全仓 Glob `acceptance_lifecycle*` **0 命中**，文件不存在 | FAIL |
| 7 | `07-TEST-ACCEPTANCE.md:57` | `app.so 7,635,928 B` | 实物与回归记录均为 **7,685,080 B** | FAIL（陈旧数字） |
| 8 | `07-TEST-ACCEPTANCE.md:56` 及 `s7d\window_result.json:19,21`、`session_window.dart:20`、`flutter_window.cpp:33` | 第二引擎崩溃记为 `ISSUE-021` | `06-ISSUES.md:166` 中 `0xC0000005` 为 **ISSUE-022**（ISSUE-021 是闪屏括号编译错误，第 159 行） | FAIL（编号串号） |
| 9 | `07-TEST-ACCEPTANCE.md:56` | 「并记录 `0xC0000005` 复现」 | `window_result.json` 的 `crash_repro` 为 `second_window_seen=true, crashed=false, reproduced=false`，该产物本身未记录崩溃（复现记录在 ISSUE-022 文档） | FAIL（文案与产物不符） |
| 10 | `s7e\regression.json` | 作为 S7e 回归总账 | 该文件**未被 git 跟踪**，且 `head_at_run=81e3e73`，早于当前 HEAD `c81dc5b` | FAIL（未绑定最终 HEAD） |

### 3.3 核对通过的部分

- **B8-09 状态标注正确**：`01-FEATURE-INVENTORY.md:133` 标 `DEFERRED`，第 171/173 行写明实现（`sessionWindowMain`、`SessionWindow`、`agent_workbench/windows` 通道、`AttachedBackendSupervisor`）与开关 `AW_SESSION_WINDOWS` 保留、默认 `supportsSessionWindows=false`、不计入 r11 门槛；与 `06-ISSUES.md:176` 用户决定一致。
- **r11 修订条款正确**：`MIGRATION-STATE.md:26` 已将 B8-09 降级为延期交付、移出 r11 门槛，措辞与用户决定实质一致（「不再投入多引擎排查」仅见于 ISSUE-022，STATE 保留的是未来复验路径，非矛盾）。
- **07 文档抽查 12 条证据行**（`acceptance_ui_s7a.py`、`acceptance_memory_s7b.py`、`acceptance_ui_s7b.py`、`acceptance_logs_s6.py`、`acceptance_ui_s6.py`、`acceptance_api_s1.py`、`acceptance_ui_s5.ps1`、`acceptance_ui_s7c_tray.py`、`acceptance_ui_s7d_window.py`、`s7b3_markdown.py`、`s7b3_printwindow.py`、`s4_ui_result.json`）路径与内容均真实存在，`ok` 标志与计数对得上。
- **✅ 功能项抽查 9 项**（B1-01/B2-02/B2-04/B2-05/B3-01/B5-01/B6-01/B8-01/B1-07）在代码中均为真实实现，未发现「标 ✅ 但只有桩代码」的条目；`frontend\lib` 全量扫描 `UnimplementedError|TODO|stub|占位` 仅 1 处界面提示文案。

---

## 4. 移除前依赖安全审计（判据 4）—— PASS

### 4.1 旧 GUI 资产范围

- `src\agent_workbench\ui\`：**27 个 .py 文件，13,312 行**。
- Qt 引用仅存在于三处：
  - `src\agent_workbench\app.py:14-17`（PySide6 QtCore/QtGui/QtWidgets、qasync）、`:19`（`agent_workbench.ui.design`）、`:125-126`（惰性导入 `ui.bridge.UiBridge`、`ui.main_window_v2.MainWindowV2`）；
  - `src\agent_workbench\__main__.py:1`（`from agent_workbench.app import main`，间接拉入 Qt，自身无直接 import）；
  - `pyproject.toml:13` `PySide6==6.12.0`、`:14` `qasync==0.28.0`（均在**核心 dependencies**）、`:33` `[project.scripts] agent-workbench = "agent_workbench.app:main"`（入口仍指向旧 GUI）。`requirements.lock:30-40` 另含 PySide6 组件与 `shiboken6`。
- Qt 相关测试：**11 个**（`test_chat_scroll.py`、`test_composer_stop.py`、`test_error_card_integration.py`、`test_error_card_ui.py`、`test_execution_status_bar.py`、`test_memory_acceptance.py`、`test_memory_center_ui.py`、`test_memory_interactions.py`、`test_new_agent_dialog_routes.py`、`test_session_deletion.py`、`test_workspace_ui.py`）。

### 4.2 核心模块零 Qt 依赖的证明

执行（PowerShell，`src\` 全量，排除 `ui\`、`app.py`）：

```powershell
Get-ChildItem 'G:\AgentWorkbench\src' -Recurse -File -Filter *.py |
  Where-Object { $_.FullName -notmatch '\\ui\\' -and $_.Name -ne 'app.py' } |
  Select-String -Pattern 'PySide6|qasync|shiboken|agent_workbench\.ui'
```

- 结果：**命中 0 处**（含 `__main__.py`、`server.py`）。
- 覆盖目录：`api\`、`application\`、`adapters\`、`domain\`、`messaging\`、`providers\`、`runtime\`、`security\`、`storage\`、`tools\`、`utils\`——均无 Qt 引用；`server.py:5` 为 FastAPI 入口，不触 Qt。
- 动态依赖排查：`src\` 内 `import_module|__import__|entry_points|importlib` **0 命中**，不存在字符串反射加载旧 UI 的路径。

**判定 PASS**：API 路由、Runtime、Task Planner、Agent 调度、存储与工具链移除旧 GUI 后不受影响。

### 4.3 移除阶段须同步处理（本阶段仅记录，不代执行）

1. `pyproject.toml:13-14` 核心依赖中的 PySide6/qasync，与 `requirements.lock:30-40`；
2. `pyproject.toml:33` `[project.scripts]` 入口（现指向 `app:main`）；
3. `packaging\AgentWorkbench.spec:28` PyInstaller 打包入口（现分析 `agent_workbench/app.py`）；
4. `start-gui.cmd`（`pythonw.exe -m agent_workbench` → `app.main`）；
5. 11 个 Qt 测试与两个遗留脚本 `scripts\acceptance_p1_ui.py:17-18,25-26,113`、`scripts\p0_verify.py:61,71-75`（仍 import PySide6 / `agent_workbench.ui.main_window`）。

---

## 5. 回滚点（判据 5）—— FAIL（部分）

| 核对项 | 事实 | 判定 |
|---|---|---|
| 标签 `backup/pre-flutter-migration` | 存在，轻量标签，指向 `0a2d644fe958cea5eb685d80fac25b0fbda9524c`（2026-12-01 00:18:15 +0800） | PASS |
| `.snapshots\pre-flutter-migration.bundle` | 存在，15,833,234 B；`git bundle verify` → **okay**、`records a complete history`；含 6 个 refs，`HEAD` = `0a2d644` | PASS |
| 覆盖范围 | 标签/bundle 均停在 `0a2d644`；`backup/pre-flutter-migration...HEAD` = `0 / 20`，即**落后当前 HEAD 20 个提交** | **FAIL** |
| 远端冗余 | 本地 `feature/flutter-migration` **无远端跟踪分支**（仅 `remotes/origin/main`），20 个迁移提交只存于本地 | **FAIL** |
| 移除前 HEAD 记录 | `c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`，分支 `feature/flutter-migration`；工作区无已修改跟踪文件，仅 1 个未跟踪产物 `artifacts/migration/s7e/regression.json` | PASS（HEAD 已记录） |

可恢复性：现有备份**可**退回到迁移前基线 `0a2d644`（仓库损坏时可 `git clone <bundle>` 重建）；**不能**退回当前状态。原因：bundle 不含标签之后的 20 个提交；分支未推远端；未跟踪的 `regression.json` 不在 git 也不在 bundle；`08-ROLLBACK.md` 登记的 `b2c6075` 同样不在 bundle 内。

放行前须补做：① 对移除前 HEAD 打新标签并生成新 bundle；② 将 `feature/flutter-migration` 推送到远端（或至少离线归档新 bundle）；③ 归档未跟踪验收产物。

---

## 6. B8-09 延期项核实（不构成阻塞，但必须证明「默认关闭」）

用户决定将 B8-09 转为延期交付项，要求「实现、开关、故障记录保留，默认禁用，不影响主流程」。复核方在未设置 `AW_SESSION_WINDOWS` 的默认环境下实测：

| 断言 | 实测结果 | 判定 |
|---|---|---|
| `openSession` 返回 unsupported | 返回 `PlatformException(unsupported, …)`，走不支持分支，未抛未捕获异常、未崩溃 | PASS |
| 窗口数量恒为 1 | `session_windows = 0`、`window_count = 1` | PASS |
| 进程不崩 | 进程存活，`ui_exit_code = 0`，日志中无 `0xC0000005`；`backend_removed = true`；两轮复跑一致 | PASS |

代码侧旁证：`frontend\windows\runner\flutter_window.cpp:35-39` 仅当 `AW_SESSION_WINDOWS=1` 才启用；`frontend\lib\windows\session_window.dart:21-28` 通道异常时回落 `false`；原生 `session_window.cpp/.h` 仍在树内（4,131 B / 1,576 B），实现与开关均未被删除。

---

## 7. 逐项结论汇总

| 判据 | 结论 | 阻塞 | 证据 |
|---|---|---|---|
| 1 亲自重跑 | PASS | 否 | `s_000vQGjavmO\artifacts\s7e_recheck_*.log` |
| 2 截图真实界面 | PASS | 否 | `artifacts\migration\s7b3\capture\printwindow.png`（61,917 B） |
| 3 文档与事实一致 | FAIL（部分） | **是（门槛 B）** | 10 处，见 §3 |
| 4 依赖安全审计 | PASS | 否 | §4 grep 命中 0 |
| 5 回滚点 | FAIL（部分） | **是（门槛 A）** | §5 |
| 附：B8-09 默认禁用 | PASS | 否 | `s7e_recheck_b8_09_window.json` |

**最终判定：暂不放行。** 代码层面已具备移除条件（第 1、2、4 项与 B8-09 默认禁用均通过），但第 5 项回滚点覆盖不足属安全类必做项，第 3 项文档夸大属验收口径必做项。两项补齐后即可执行旧 GUI 移除，无需重跑全量回归，只需书面确认修正内容。

---

# §8 收口复核（移除后）

## 8.0 复核对象与时点

- 起始 HEAD：`10674dd`（`test(s7e): record the post-removal re-runs and rebuild the runner`，07:13:23）。
- 复核期间 HEAD 被并发推进至 `77727f8`（`docs(s7e): correct bundle coverage, S7 state block and crash repro wording`，07:21:00）。已核验 `10674dd..77727f8` 仅改动 `MIGRATION-STATE.md`、`07-TEST-ACCEPTANCE.md` 与两张验收产物（`printwindow.png` 61,899→61,942 B、`printwindow_result.json`），`src/`、`frontend/lib/`、`frontend/windows/`、`tests/`、`scripts/` **零差异**，故本节结论对 `10674dd` 与 `77727f8` 同样成立。
- 纪律：只读复核，未修改源码/文档，未执行任何 git 写操作，未删除仓库文件。唯一磁盘变化是验收脚本自身回写的 `artifacts/migration/s7d/window_result.json`。

## 8.1 亲自重跑（判据 1）—— PASS（4/4）

| 项目 | 退出码 | 第一手关键数字 | 判定 |
|---|---|---|---|
| `python -m pytest -q` | 0 | **246 passed / 1 skipped / 0 failed / 0 error**，144.95s；日志无 `ModuleNotFoundError`、无 PySide6/qasync/shiboken6/`agent_workbench.ui` 导入失败 | PASS |
| `flutter analyze`（frontend） | 1（info 导致的既定非零） | **0 error / 0 warning / 49 info**，`49 issues found (ran in 2.5s)` | PASS |
| `acceptance_ui_s7b3_printwindow.py` | 0 | `sessions_loaded=true`、`ui_exit_code=0`、`backend_removed=true`、`window_found=true`；BMP 5,184,054 B / **PNG 61,942 B** | PASS |
| `acceptance_ui_s7d_window.py`（未设 `AW_SESSION_WINDOWS`） | 0 | `unsupported`、`session_windows=0`、`window_count=1`、`ui_exit_code=0`、`backend_removed=true`、`ok=true`；门控路径无 `0xC0000005`；错误文案实测为 **ISSUE-022**，无 ISSUE-021 | PASS |

交叉核对：246 = 330 − 84，与删除的 10 个 Qt 测试 + `test_session_deletion.py` 精简量吻合；`flutter analyze` 的 0/0/49 与 `artifacts\migration\s7e\analyze.log`（07:02:05 重新生成，尾部 `49 issues found`）一致；`agent_workbench_ui.exe` 内字符串为 ISSUE-022、不含 021，与 s7d 运行时文案一致。

## 8.2 门槛 B 抽查（我抽了 7 处）

| # | 抽查点 | 结论 |
|---|---|---|
| 1 | `01-FEATURE-INVENTORY.md` 汇总与前端口径 | **已改对**：我重新解析表格，70 条 = 69 ✅ + 1 DEFERRED，无 N/A、无 WIP；「前端功能 68 项」已改为 70 |
| 2 | `MIGRATION-STATE.md` 旧统计（原 52/62 行） | **已改对**：现为 69 ✅ / 1 DEFERRED，ui 文件数 27，r11 条款与用户决定一致 |
| 3 | `07-TEST-ACCEPTANCE.md` app.so 体积 | **已改对**：7,685,080 B，与磁盘实物一致 |
| 4 | `07-TEST-ACCEPTANCE.md` ISSUE 编号 | **已改对**：本文档 ISSUE-021 已清零；运行时实测文案为 ISSUE-022 |
| 5 | `07-TEST-ACCEPTANCE.md:56` crash_repro 表述 | **已改对**（`77727f8` 后）：现记录两次运行「一次 seen=true/crashed=false、一次 seen=false/crashed=true（0xc0000005），reproduced 均为 false」，与产物字段一致 |
| 6 | `artifacts/migration/s7e/regression.json` 入库与绑定 | **已改对**：已被 git 跟踪，`head_at_run=c81dc5b` |
| 7 | `docs/migration/08-ROLLBACK.md` §5 远端失败待办 | **已如实记录**（github.com:443 代理不通） |

排除的误报：审计方另报「`STATE:62` 记 241 passed/删 89」与「crash_repro 两字段与产物颠倒」两处，经我亲读原文与 `s7d/window_result.json`（`second_window_seen=true / crashed=false / reproduced=false`）均不成立——文档实为 246/84，且字段方向正确，已排除。

仍存在的文档瑕疵（**非阻塞**）：

- `MIGRATION-STATE.md:70` 仍留旧结论「旧 GUI…必须保留；B8-09 交付前不得移除」，与同文件第 61 行「S7 已完成、已移除」直接矛盾；
- `MIGRATION-STATE.md:74`「`git log -1` = 0a2d644；备份 tag 与 bundle 已生成，可完整回滚」为迁移前口径未更新；
- `README.md:67` 目录说明仍列 `ui/  Qt 界面…`；
- `MIGRATION-STATE.md:63/67` 用「完整 bundle / 完整历史」描述覆盖范围，而第 31 行写的是「截至 `ad6c274`」——后者准确，前者易误读。

## 8.3 残留运行时引用（判据 2）—— PASS（附清理项）

- `src/`、`tests/`、`scripts/`、`packaging/`、`pyproject.toml`、`requirements.lock`、`*.cmd` 内 `PySide6` / `qasync` / `shiboken` / `agent_workbench.ui` / `agent_workbench.app`：**运行时命中 0**；唯一文本命中是 `__main__.py:4` 的 docstring 历史说明（不 import）。
- 入口已全部收口：`pyproject.toml:31` `agent-workbench = "agent_workbench.api.server:main"`；`src/agent_workbench/__main__.py:11` 导入 `api.server.main`；`agent_workbench.app` 已不可解析。
- `src/` 内 `import_module|__import__|entry_points|importlib` 命中 0，无反射加载旧 UI 路径。
- 遗留 1：`src\agent_workbench\ui\` 目录仅剩 16 个未跟踪 `.pyc`（被 `.gitignore` 忽略）。实证无 `.py` 源码时不可导入（`import agent_workbench.ui.bridge` → `ModuleNotFoundError`），无功能风险，建议清理。
- 遗留 2：`.venv\Lib\site-packages` 已无 PySide6/qasync/shiboken6 的 `dist-info`（包管理器层面确已卸载），但**目录空壳仍在**（`PySide6` 目录 16 个条目：`include/lib/plugins/qml/...`），导致 `import PySide6` 静默成功（命名空间包）而非报错；真实子模块（`QtWidgets`、`qasync.QEventLoop`）不可用。建议删除空壳，避免日后掩盖依赖缺失。

## 8.4 移除范围是否越界（判据 3）—— PASS

`git diff --name-status c81dc5b..10674dd` 共删除 **43** 个文件：

- 旧 GUI 专属 28：`src/agent_workbench/app.py` + `src/agent_workbench/ui/` 27 个 `.py`；
- Qt 测试 10：`test_chat_scroll.py`、`test_composer_stop.py`、`test_error_card_integration.py`、`test_error_card_ui.py`、`test_execution_status_bar.py`、`test_memory_acceptance.py`、`test_memory_center_ui.py`、`test_memory_interactions.py`、`test_new_agent_dialog_routes.py`、`test_workspace_ui.py`；
- Qt 验收/调试 2：`scripts/acceptance_p1_ui.py`、`docs/design/ui-v2/render_app_shots.py`；
- 运行时探针/调试产物 3：`artifacts/migration/s7e/dbg_s7d.py`、`s7d_root/runtime/ui_probe.json`、`ui_ready.json`（可再生成的临时态，不属主证据）；
- 文档：**零删除**。

`src/agent_workbench/` 下仅 `__main__.py` 被修改，其余 11 个目录（api/application/adapters/domain/messaging/providers/runtime/security/storage/tools/utils）**零删除**。`test_session_deletion.py` 保留且仅剩 3 条后端用例。**未发现越界删除。**

## 8.5 门槛 A 回滚点（判据 4）—— FAIL（单点阻塞）

| 核对项 | 第一手事实 | 判定 |
|---|---|---|
| 标签 `backup/pre-gui-removal` | 存在，轻量标签，→ `ad6c274`；该 commit 树内仍有 `ui/` 27 个 `.py` 与 `app.py`，确为移除前状态 | PASS |
| `.snapshots/pre-gui-removal.bundle` | 19,510,936 B；`git bundle verify` → `okay`、`records a complete history`；7 个 refs | PASS（文件完整性） |
| 覆盖范围 | `git bundle list-heads` 全部 ref 均指向 `ad6c274`（含 `refs/heads/feature/flutter-migration`、`HEAD`、`refs/tags/backup/pre-gui-removal`）；文件创建时间 **07:02:22**，早于 `bc14190`(07:07:35) 与 `10674dd`(07:13:23)；克隆到临时目录后 `git cat-file -t bc14190` / `10674dd` 均 `Not a valid object`；bundle 内 58 个提交 vs 分支 60 个 | **FAIL** |

**结论**：该 bundle 只覆盖「移除前」状态，**不含** `bc14190`/`10674dd`/`77727f8`。转述中「`git bundle create --all` 已包含移除后提交」不成立——实际是在 `ad6c274` 时点生成的。`MIGRATION-STATE.md:31` 的描述（「截至 `ad6c274`」）反而是准确的。

关于远端推送失败：**离线完整 bundle 本身足以作为放行回滚点**，`github.com:443` 代理不通不必作为阻塞理由（前提是 bundle 在最新 HEAD 重新生成并 verify 通过）。但「未推远端 + bundle 仍停在移除前」两者叠加时，`bc14190`/`10674dd`/`77727f8` 仅有本机一份，属真实单点风险。

## 8.6 收口判定

**FAIL —— 单点阻塞：回滚点未覆盖移除后提交。**

| 判据 | 结论 |
|---|---|
| 1 移除后亲自重跑（pytest / analyze / PrintWindow / s7d） | PASS |
| 2 无残留运行时 Qt 引用（含旧 UI 包） | PASS（2 项非阻塞清理：`.pyc` 残留、venv 空壳） |
| 3 移除范围未越界、核心模块零删除 | PASS |
| 4 回滚点覆盖移除后状态 | **FAIL** |
| 门槛 B 文档修正 | 10 处已改对（抽查 7 处全部成立），4 处陈旧措辞遗留（非阻塞） |

解除阻塞只需一条命令（建议在 `77727f8` 或其后 HEAD 执行）：

```powershell
C:\Program Files\Git\cmd\git.exe bundle create .snapshots\pre-gui-removal.bundle --all
C:\Program Files\Git\cmd\git.exe bundle verify .snapshots\pre-gui-removal.bundle
C:\Program Files\Git\cmd\git.exe bundle list-heads .snapshots\pre-gui-removal.bundle   # 确认 feature/flutter-migration = 当前 HEAD
```

验收判据：`list-heads` 中 `refs/heads/feature/flutter-migration` 等于当前 HEAD；将新 bundle 克隆到临时目录后 `git cat-file -t 10674dd` 成功。满足后即可判定 **PASS**，其余判据无需重跑。

## 8.7 收口确认（回滚点补齐后）

复核范围：仅回滚点这一项。判据 1–4 已在上节以第一手证据通过，本节未重跑。复核时 HEAD：`124e85f575005e13eedca018a72e7f6b28c1bf70`。

| 核对项 | 第一手结果 | 判定 |
|---|---|---|
| `git bundle verify .snapshots\s7e-complete.bundle` | 19,843,253 B（07:30:50）；输出 `HEAD` = `124e85f…`、`The bundle records a complete history`、`… is okay` | PASS |
| `git bundle list-heads` 与 `git rev-parse HEAD` 比对 | `refs/heads/feature/flutter-migration` = `124e85f575005e13eedca018a72e7f6b28c1bf70`，与 `rev-parse HEAD` **完全一致**；另含 `refs/tags/migration/s7e-complete` = `10674dd`、`backup/pre-gui-removal` = `ad6c274`、`backup/pre-flutter-migration` = `0a2d644` | PASS |
| clone 到临时目录后解析提交 | `git clone` 退出码 0，克隆 HEAD = `124e85f…`；`cat-file -t` 结果：`124e85f` = commit、`bc14190` = commit、`ad6c274` = commit（另 `10674dd`/`77727f8`/`0608108` 均 = commit） | PASS |
| 克隆内容语义 | 克隆内 `ls-tree ad6c274 src/agent_workbench/` 含 `app.py` 与 `ui`；`ls-tree 124e85f` 两者均无——两个恢复点语义正确 | PASS |
| `08-ROLLBACK.md` 表述 | 第 12 行明写 `pre-gui-removal.bundle`「按设计只到移除前 `ad6c274`（不含 `bc14190` 之后的移除提交）」；第 13 行登记 `s7e-complete.bundle`「`refs/heads/feature/flutter-migration` 等于生成时的 HEAD；含移除后全部提交，用于整仓离线恢复」；第 67 行「**不要**把它当作最新状态的备份；最新状态看 `.snapshots/s7e-complete.bundle`」 | PASS |
| `MIGRATION-STATE.md` 表述 | 第 31 行已并列登记三个 bundle，并分别标注「`pre-gui-removal`（19.5MB，截至移除前 `ad6c274`）」与「`s7e-complete`（19.8MB，含移除后全部提交）」 | PASS |

**本节判定：PASS。** 回滚点已覆盖移除后当前状态：离线 bundle 可完整重建 `124e85f`，且同一份 bundle 内同时保留 `ad6c274`（旧 GUI 移除前，含 `ui/` 与 `app.py`）与 `bc14190`（移除提交），既可回滚移除本身，也可整仓离线恢复。远端推送失败不再构成阻塞——离线冗余已具备。

遗留瑕疵（**非阻塞**，不影响放行）：

1. `08-ROLLBACK.md:68` 末尾仍写「当前离线冗余为 `.snapshots/pre-gui-removal.bundle`（完整历史）」，与同文件第 67 行及实际（应为 `s7e-complete.bundle`）矛盾，属编辑遗漏。
2. `MIGRATION-STATE.md:63/:67` 的「回滚点」段只列 `pre-gui-removal`，未同时列 `s7e-complete`（第 31 行已列，故不算误述最新备份）。
3. 标签 `migration/s7e-complete` 指向 `10674dd`，比当前 HEAD `124e85f` 少 2 个纯文档提交；恢复时以 bundle 的 `refs/heads/feature/flutter-migration` 为准即可，建议顺手把该标签移到 `124e85f`。

## 8.8 最终放行结论（2026-12-01）

**PASS —— 允许放行 Flutter 正式迁移交付。**

- 判据 1（移除后亲自重跑 pytest 246/1、analyze 0 error/0 warning/49 info、PrintWindow 三断言、s7d 门控 ISSUE-022）：PASS
- 判据 2（无残留运行时 `PySide6`/`qasync`/`shiboken`/`agent_workbench.ui` 引用）：PASS
- 判据 3（移除范围未越界，核心 11 个后端目录零删除）：PASS
- 判据 4（回滚点覆盖移除后当前 HEAD，bundle 可 clone、可解析 `124e85f`/`bc14190`/`ad6c274`）：PASS
- 门槛 B（文档统计与证据登记 10 处修正，抽查 7 处成立）：PASS

放行后仍建议处理（不阻塞交付）：清 `src\agent_workbench\ui\` 的 16 个未跟踪 `.pyc`、清 `.venv` 中 PySide6/qasync/shiboken6 空壳目录、修正 `08-ROLLBACK.md:68` 与 `MIGRATION-STATE.md:63/:67` 的措辞、`README.md:67` 删除 `ui/` 行、网络恢复后执行 `git push -u origin feature/flutter-migration --tags`。
