# s7e 移除后收口复核 —— 独立验收 findings（第一手实测）

- 复核角色：独立验收复核员，只读复核，未修改仓库源码/文档，未执行任何 git 写操作（add/commit/tag/checkout），未删除任何仓库文件。
- 机器：PC-20241230CYSW（Windows，pwsh 7.6.4）；仓库：`G:\AgentWorkbench`；分支：`feature/flutter-migration`。
- 工具口径：git=`C:\Program Files\Git\cmd\git.exe`；Python=`G:\AgentWorkbench\.venv\Scripts\python.exe`（3.12）；Flutter=`G:\AgentWorkbench\.tools\flutter\bin\flutter.bat`。
- 跑前环境（各 runner 脚本内设置）：`PATH` 前置 Git/cmd、System32、Windows；`APPDATA=C:/Users/admin/AppData/Local/Temp/aw-flutter-appdata`；`FLUTTER_SUPPRESS_ANALYTICS=true`；**未设置 PUB_CACHE**。

## 0. HEAD 漂移如实记录（重要）

- 复核开始时 HEAD：`10674ddb735a8e2ac8f3c4b4f1d359abc2372c8b`（约束基线）。
- 第 1～3 项（pytest / analyze / printwindow）实测时 HEAD 均为 `10674dd`。
- 第 4 项（s7d）实测前，HEAD 被并发的主 Agent 推进一个提交：`77727f88439092501bc7336e0add74887bada385`（`docs(s7e): correct bundle coverage, S7 state block and crash repro wording`，父提交即 10674dd）。
- 代码一致性核验：`git diff --name-only 10674dd 77727f8 -- src frontend tests scripts` **为空**；两提交间改动仅为 `docs/migration/*.md` 与验收产物（s7b3 的 png/result.json），**运行代码与发货二进制未变**。s7d 实测结论对 10674dd 基线同样成立。
- 复核结束后工作区改动：仅 `artifacts/migration/s7d/window_result.json`（验收脚本自身回写的结果文件，属脚本设计行为，非人工编辑源码/文档）。

## 1. 全量 pytest -q

| 项 | 记录 |
|---|---|
| 命令 | `.venv\Scripts\python.exe -m pytest -q`（cwd=`G:\AgentWorkbench`，与既有 `pytest-after-removal.log` 同口径；pyproject 配置 `testpaths=["tests"]`、`asyncio_mode=auto`） |
| 退出码 | **0** |
| 关键数字 | **246 passed / 1 skipped / 0 failed / 0 error**；pytest 报时 `144.95s (0:02:24)`；runner 墙钟 `147.01s` |
| 导入失败核验 | 日志全文扫描：**无** `ModuleNotFoundError`、`ImportError`、`PySide6`、`qasync`、`shiboken6`、`agent_workbench.ui` 命中；唯一告警为既有 `pytest_asyncio` 的 `asyncio_default_fixture_loop_scope` 弃用提示 |
| 判定 | **PASS** |
| 原始日志 | `C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQZP6VMF\artifacts\s7e-closure-pytest.log` |
| runner 脚本 | 同目录 `s7e-closure-run-pytest.ps1` |

与主 Agent 声称值差异：
- 主 Agent 移除后日志：`246 passed, 1 skipped in 143.51s`；移除前：`330 passed, 1 skipped in 211.60s`。
- 本次实测 `246/1` 与移除后口径**一致**；passed 较移除前减少 **84**，与「移除 84 条 Qt 测试」的预期吻合；耗时差 +1.44s，属正常波动。
- 旁证（非测试结论）：venv 的 site-packages 内仍残留空壳目录 `PySide6/`、`qasync/`、`shiboken6/`，`src/agent_workbench/ui/` 仅剩 `__pycache__` 旧字节码（无 `.py` 源码，`git ls-files` 为空）；实测 `import PySide6.QtWidgets` → `ModuleNotFoundError: No module named 'PySide6.QtWidgets'`，真实 Qt 绑定已不可用。

## 2. flutter analyze

| 项 | 记录 |
|---|---|
| 命令 | `G:\AgentWorkbench\.tools\flutter\bin\flutter.bat analyze`（cwd=`G:\AgentWorkbench\frontend`） |
| 退出码 | **1**（Flutter 行为：只要存在任何 issue——含 info 级 lint——analyze 即返回非 0；非编译错误） |
| 关键数字 | **0 error / 0 warning / 49 info**；总结行 `49 issues found. (ran in 2.5s)`；runner 墙钟 `5.79s` |
| 判定 | **PASS**（门控口径：0 error、0 warning；49 条均为 info 级 lint） |
| 原始日志 | `C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQZP6VMF\artifacts\s7e-closure-analyze.log` |
| runner 脚本 | 同目录 `s7e-closure-run-analyze.ps1` |

与主 Agent 声称值差异：主 Agent 基线 `0 error / 0 warning / 49 info`（2.5s）；本次分项与总数**完全一致**，无差异。

## 3. 真实桌面脚本 acceptance_ui_s7b3_printwindow.py

| 项 | 记录 |
|---|---|
| 命令 | `.venv\Scripts\python.exe scripts\acceptance_ui_s7b3_printwindow.py`（cwd=`G:\AgentWorkbench`） |
| 跑前环境 | `AW_BASE_DIR=G:\AgentWorkbench\artifacts\migration\s7b3\root`；`AW_REPO_ROOT=G:\AgentWorkbench`；`AGENT_WORKBENCH_DATA_DIR=<base dir root>`（base dir，**非** data 子目录）；`AW_TRAY=0`。脚本内部会重设 `AW_BASE_DIR`/`AW_REPO_ROOT` 并从子进程剔除 `AGENT_WORKBENCH_DATA_DIR`，后端由监督进程按 `--data-dir=<base dir>` 派生 data 目录 |
| 退出码 | **0**；墙钟 `10.29s` |
| 关键数字 | `sessions_loaded=true`；`ui_exit_code=0`；`backend_removed=true`；`window_found=true`；BMP `5,184,054 B`；**PNG `61,942 B`**；`ui_ready.json` 旁证：`sessions=1`、`sessions_loaded=true`、pid 5508、渲染 1424x861 |
| 判定 | **PASS** |
| 原始日志 | `C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQZP6VMF\artifacts\s7e-closure-printwindow.log` |
| runner 脚本 | 同目录 `s7e-closure-run-printwindow.ps1` |

与主 Agent 声称值差异：
- 主 Agent 独立复跑基线：`sessions_loaded=true`、`ui_exit_code=0`、`backend_removed=true`、PNG `61,917 B`（更早基线 61,489 B）。
- 三项断言（sessions_loaded / exit 0 / backend_removed）**全部一致**；PNG 本次 `61,942 B`，较 61,917 B 多 25 B，属窗口画面渲染轻微波动，不影响断言。

## 4. 门控脚本 acceptance_ui_s7d_window.py（默认关闭路径）

| 项 | 记录 |
|---|---|
| 命令 | `.venv\Scripts\python.exe scripts\acceptance_ui_s7d_window.py`（cwd=`G:\AgentWorkbench`）；全程**不设置** `AW_SESSION_WINDOWS`（默认关闭门控路径） |
| 退出码 | **0**；墙钟 `92.64s` |
| 门控关键数字 | `probe_written=true`；`probe_error=PlatformException(unsupported, independent session windows are disabled (ISSUE-022), null, null)`；`session_windows=0`（`probe_windows=0`）；`window_count=1`（标题 `AgentWorkbench`）；`alive_after_probe=true`；`ui_exit_code=0`；`backend_removed=true`；`ok=true`；`session_count=1` |
| 崩溃核验 | 门控路径**无** `0xC0000005`（日志不含 `c0000005` / `3221225781`）；`ui_exit_code=0` |
| 编号核验 | 运行结果文案为 **ISSUE-022**；**ISSUE-021 未出现**（`ISSUE_022_PRESENT=True`，`ISSUE_021_PRESENT=False`）。该结论取自实测 `window_result.json`，非读文档 |
| 判定 | **PASS**（门控断言全部满足） |
| 原始日志 | `C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQZP6VMF\artifacts\s7e-closure-s7d-window.log` |
| runner 脚本 | 同目录 `s7e-closure-run-s7d.ps1` |

与主 Agent 声称值差异：
- 门控断言（unsupported、session_windows=0、window_count=1、ui_exit_code=0、backend_removed、ok=true）与主 Agent 当前 `window_result.json` **一致**。
- 编号：本轮实测运行文案为 **ISSUE-022**；早期独立复核文档曾记录 `ISSUE-021`（修复前口径），本次实测确认线上文案已为 022，旧编号 021 在结果中不复存在。
- 非门控的崩溃复现阶段（`AW_SESSION_WINDOWS=1`，仅留证、不卡构建）：本次 `second_window_seen=true`、`crashed=false`、`exit_code=null`、`reproduced=false`，**本轮未复现** 0xc0000005；主 Agent 批次记录为 `crashed=true`、`exit_code_hex=0xc0000005`、`reproduced=false`。该阶段不属于本次门控范围，差异如实保留：门控默认关闭路径稳健、无崩溃；标志位崩溃复现存在时机波动。

## 汇总

| # | 检查项 | 退出码 | 关键数字 | 判定 |
|---|---|---|---|---|
| 1 | pytest -q | 0 | 246 passed / 1 skipped / 0 failed / 0 error；144.95s | PASS |
| 2 | flutter analyze | 1（info-only 非零，Flutter 既定行为） | 0 error / 0 warning / 49 info | PASS |
| 3 | printwindow 桌面脚本 | 0 | sessions_loaded=true、ui_exit_code=0、backend_removed=true、PNG 61,942 B | PASS |
| 4 | s7d 门控脚本 | 0 | unsupported、session_windows=0、window_count=1、ui_exit_code=0、ISSUE-022、无 0xC0000005 | PASS |

总体结论：移除旧 PySide6 GUI 后，后端测试、静态分析、真实桌面窗口加载与会话窗口门控四条路径在本批第一手实测中均通过；未发现旧 GUI 导入残留导致的失败，未发现 error/warning 级静态问题，默认关闭路径无原生崩溃，错误文案编号为 ISSUE-022。唯一需向主 Agent 提示的事实：复核期间 HEAD 被并发提交推进至 77727f8（文档+产物，无代码改动）；s7d 标志位崩溃复现阶段本轮未复现（非门控项，存在时机波动）。
