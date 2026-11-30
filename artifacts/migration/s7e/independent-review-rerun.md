# S7e 独立验收复核 findings（亲自重跑第一手证据）

- 复核机器：PC-20241230CYSW（Windows NT，本机）
- 仓库：`G:\AgentWorkbench`，分支 `feature/flutter-migration`，HEAD `c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`
  （提交时间 2026-12-01 06:37:27 +0800，"fix(s7e): render owner and progress pills on the task detail"）
- 工具链：Flutter 3.50.1 stable / Dart 3.14.0；Python 3.12（`G:\AgentWorkbench\.venv\Scripts\python.exe`）
- 环境约定：PATH 前置 Git/System32；`APPDATA=C:/Users/admin/AppData/Local/Temp/aw-flutter-appdata`；`FLUTTER_SUPPRESS_ANALYTICS=true`；**全程未设置 PUB_CACHE**。
- 复核 artifacts 根目录（本文所有相对证据路径均在此目录下）：
  `C:\Users\admin\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\38457241671637506\agents\s_000vQGjavmO\artifacts`

## 汇总

| # | 项目 | 退出码 | 关键数字 | 结论（按本复核口径） |
|---|------|--------|----------|------------------------|
| 1 | 全量 pytest | 0 | 330 passed / 1 skipped / 0 failed / 0 error / 0 xfail，217.64s | **PASS** |
| 2 | flutter analyze | 1 | 49 issues（info=49，warning=0，error=0） | **FAIL（严格 0-issue 口径）**；0 error / 0 warning，余 49 条均为 info 级 lint |
| 3 | flutter build windows --release | 0 | √ Built exe；exe 148,992 B；app.so 7,685,080 B；8.7s | **PASS**（增量 up-to-date，未重链接；内容经字符串核验与当前 HEAD 一致） |
| 4 | printwindow 桌面脚本 | 0 | sessions_loaded=true；ui_exit_code=0；backend_removed=true；PNG 61,917 B | **PASS** |
| 5 | B8-09 默认禁用核实 | 0 | unsupported 通道返回；session_windows=0；window_count=1；exit=0；无 0xC0000005；backend_removed=true | **PASS** |

---

## 1. 全量 pytest

- 复核命令（与主 Agent regression.json 记录一致，工作目录 `G:\AgentWorkbench`）：
  `.venv\Scripts\python.exe -m pytest -q`
- 附加环境：`QT_QPA_PLATFORM=offscreen`，`NO_PROXY=127.0.0.1,localhost,::1`；`PUB_CACHE` 未设置。
- 退出码：**0**
- 结果数字：**330 passed, 1 skipped**；失败 0、错误 0、xfail 0（进度行无 F/E/x 标记）；耗时 **217.64s**（脚本墙钟 220.10s，含解释器启动）。
- 原始证据：
  - `s7e_recheck_pytest.log`（完整 stdout/stderr，尾部汇总行 `330 passed, 1 skipped in 217.64s (0:03:37)`）
  - `s7e_recheck_pytest.meta.txt`（exit_code / elapsed / cmd / cwd / env）
  - `run_pytest.ps1`（复跑脚本）
- 与主 Agent 日志差异：主 Agent `artifacts/migration/s7e/pytest.log` 记录 `330 passed, 1 skipped in 211.60s`；本复核通过数/跳过数完全一致，耗时差约 6s，属正常波动。无新增失败。

## 2. flutter analyze

- 复核命令（cwd `G:\AgentWorkbench\frontend`，与主 Agent 日志首行 `Analyzing frontend...` 对应）：
  `flutter analyze`
- 退出码：**1**（存在 info 级残留时 flutter analyze 即以 1 退出）
- 结果数字：**49 issues**，其中 **info=49，warning=0，error=0**；汇总行 `49 issues found. (ran in 2.5s)`（墙钟 5.93s）。
- 原始证据：
  - `s7e_recheck_analyze.log`（UTF-16LE 编码，完整 49 条 lint）
  - `s7e_recheck_analyze.meta.txt`（exit_code / 分级计数 / 汇总行）
  - `count_analyze2.py`（分级计数复核脚本）
- 与主 Agent 日志差异（注意）：
  - 主 Agent 原始 `analyze.log` 末行为 `51 issues found`，其中含 **2 条 `warning - unused_element`**（`tasks_page.dart:798` `_ownerName`、`tasks_page.dart:806` `_percent`）。
  - 主 Agent `regression.json` 自述为 `0 error, 0 warning, 49 info`。
  - 本复核在当前 HEAD（c81dc5b）重跑结果为 **49 info / 0 warning / 0 error**，与 regression.json 自述一致；那 2 条 warning 已被 c81dc5b 提交消除（该提交把 `_ownerName`/`_percent` 接入详情胶囊行，不再是死代码）。
- 口径判定：本复核任务要求「必须为 0 issue 才可 PASS」。当前仍有 49 条 info（多为 `deprecated_member_use`、`use_null_aware_elements` 等风格/弃用提示），**按严格 0-issue 口径记 FAIL**；严重度口径上 **0 error、0 warning**，不阻断编译与运行。

## 3. flutter build windows --release

- 复核命令（cwd `G:\AgentWorkbench\frontend`）：`flutter build windows --release`
- 退出码：**0**；构建阶段 8.7s（墙钟 10.67s）；输出 `√ Built build\windows\x64\runner\Release\agent_workbench_ui.exe`。
- 产物（本次重跑前后均做了快照比对）：
  - exe：`G:\AgentWorkbench\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe`
    大小 **148,992 B**，修改时间 **2026-12-01 05:51:02.636 (+08:00)**
  - 内核：`G:\AgentWorkbench\frontend\build\windows\x64\runner\Release\data\app.so`
    大小 **7,685,080 B**，修改时间 **2026-12-01 06:26:32.627 (+08:00)**
- 新鲜度核验（重要，如实记录）：
  - 本次重跑为 **增量 up-to-date 构建**：MSBuild/assemble 时间戳在 06:47:02–06:47:08 重新生成（tlog/recipe/stamp），但链接器与内核汇编判定产物已是最新，**未重链接 exe、未重写 app.so**，两者大小/时间与构建前快照完全一致。
  - 未把旧产物冒充新构建：对 `app.so` 字符串表做了 UTF-16LE 扫描，确认包含当前 HEAD 源码才有的文案 `负责人`、`进度`、`预算已阻塞`（对应 c81dc5b 在 `tasks_page.dart` 详情胶囊行新增的两个 Pill），即发货内核与当前源码一致；exe 为当日本会话内构建，非历史遗留外部二进制。
- 原始证据：
  - `s7e_recheck_build.log`、`s7e_recheck_build.meta.txt`（含 pre/post 快照）
  - `check_so_strings.py`、`check_so_enc.py`、`check_so_utf16.py`（字符串核验脚本）
  - `inspect_build.ps1`、`inspect_build2.ps1`（产物目录与中间产物时间戳勘查）
- 与主 Agent 日志差异：主 Agent `build.log` 为 8.3s `√ Built ...agent_workbench_ui.exe`；regression.json 记录 app.so 7,685,080 B，大小与本复核一致。

## 4. 真实桌面脚本 acceptance_ui_s7b3_printwindow.py

- 复核命令（cwd `G:\AgentWorkbench`）：
  `.venv\Scripts\python.exe scripts\acceptance_ui_s7b3_printwindow.py`
- 环境变量（脚本内部也会重设 `AW_BASE_DIR`/`AW_REPO_ROOT`，并从子进程环境剔除 `AGENT_WORKBENCH_DATA_DIR`；后端由监督进程以 `--data-dir=<base dir>` 派生 data 目录）：
  - `AW_BASE_DIR=G:\AgentWorkbench\artifacts\migration\s7b3\root`
  - `AW_REPO_ROOT=G:\AgentWorkbench`
  - `AGENT_WORKBENCH_DATA_DIR=G:\AgentWorkbench\artifacts\migration\s7b3\root`（base dir，非 data 目录本身）
  - `AW_TRAY=0`
- 退出码：**0**；墙钟 10.46s。
- 三个关键断言（取自脚本写出的结果 JSON，非人工推断）：
  - **sessions_loaded = true**
  - **ui_exit_code = 0**
  - **backend_removed = true**
  - 附带：window_found=true；BMP 5,184,054 B；PNG `G:\AgentWorkbench\artifacts\migration\s7b3\capture\printwindow.png`，**61,917 B**。
  - 旁证：`s7b3\root\runtime\ui_ready.json` 记录 `sessions=1, sessions_loaded=true, pid=5704`。
- 结果 JSON 全文路径：`G:\AgentWorkbench\artifacts\migration\s7b3\printwindow_result.json`；复核副本：`s7e_recheck_printwindow_result.json`。
- 原始证据：`s7e_recheck_printwindow.log`、`s7e_recheck_printwindow.meta.txt`、`s7e_recheck_printwindow_result.json`、`run_printwindow.ps1`。
- 与主 Agent 日志差异：主 Agent 基线 `sessions_loaded=true`、PNG 61,489 B、exit 0、backend_removed=true；本复核三项断言一致，PNG 体积差 428 B（画面渲染轻微差异，不影响断言）。

## 5. B8-09 独立会话窗口 —— 默认禁用核实（延期交付项）

- 实际手段：未改动仓库任何源码；在复核 artifacts 目录自写探测脚本 `b8_09_probe.py`，改编自仓库 `scripts/acceptance_ui_s7d_window.py` 的 `gated_phase`（仅默认关闭路径，**未执行** `AW_SESSION_WINDOWS=1` 的崩溃复现阶段）。脚本复用仓库 `acceptance_ui_s7b3_markdown.seed` 播种独立数据根。
- 运行环境：`AW_SESSION_WINDOWS` 显式 pop 且全程不设置（探测结果记录 `"env_AW_SESSION_WINDOWS": "<unset>"`）；`AW_BASE_DIR=<复核目录>\b8_09_root`、`AW_REPO_ROOT=G:\AgentWorkbench`、`AGENT_WORKBENCH_DATA_DIR=<复核目录>\b8_09_root`、`AW_TRAY=0`；启动 release exe `--probe=window`。
- 跑了两轮（run1 pid 10012；run2 pid 11880），结果一致：

| 断言 | 结果（run2） | 证据值 |
|------|--------------|--------|
| 通道返回 unsupported（语义为 PlatformException，而非抛异常崩溃） | **true** | `window_error = PlatformException(unsupported, independent session windows are disabled (ISSUE-021), null, null)` |
| 会话窗口数为 0 / 窗口数量恒为 1 | **true** | `session_windows=0`；`window_count=1`；标题 `AgentWorkbench`；`session_count=1` |
| 进程不崩（无 0xC0000005） | **true** | `alive_after_probe=true`；`ui_exit_code=0`；`ui_exit_code_hex=0x0`；`is_0xC0000005=false`；`backend_removed=true` |

- 原始证据：
  - `s7e_recheck_b8_09_window.json`（run2 全量结果）
  - `s7e_recheck_b8_09_window_run1.json`（run1 全量结果）
  - `s7e_recheck_b8_09_probe.log`（标准输出/错误）
  - `b8_09_probe.py`（自写探测脚本，位于复核目录，不在仓库内）
  - `run_b8_09.ps1`（干净环境复跑脚本）
- 与主 Agent 日志差异：主 Agent `artifacts/migration/s7d/window_result.json` 的 gated 阶段 `ok=true`、unsupported、1 窗口、exit 0、backend_removed=true；其 `crash_repro` 阶段（带开关）当次未复现崩溃。本复核只对默认关闭路径取证，结论与主 Agent 默认路径一致；延期项三条定义——**默认关闭、实现保留、不影响主流程**——均有本轮第一手证据支撑。

---

## 纪律与边界说明

- 未修改仓库任何源码/文档；未执行 git add/commit/tag/checkout；未删除仓库任何文件。
- 复核过程中仅由仓库既有验收脚本自身重写了其设计输出目录下的产物（`artifacts/migration/s7b3/capture/printwindow.png`、`artifacts/migration/s7b3/printwindow_result.json`），原始副本已保存在本复核 artifacts 目录；`git status` 除上述验收产物与既存未跟踪文件 `artifacts/migration/s7e/regression.json` 外无其他改动。
- `PUB_CACHE` 全程未设置；Flutter 命令均按要求前置 Git/System32 路径并隔离 APPDATA。
- 复核结束后无残留 AW 桌面进程或后端 Python 进程（已用 CIM 命令行核查）。
