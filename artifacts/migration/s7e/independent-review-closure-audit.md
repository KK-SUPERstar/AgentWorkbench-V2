# 移除后收口复核 · 静态审计 findings

- 审计对象：`G:\AgentWorkbench`，分支 `feature/flutter-migration`，HEAD `10674ddb735a8e2ac8f3c4b4f1d359abc2372c8b`
- 提交链路（已亲自 `git log --oneline -6` 核实）：`c81dc5b` → `ad6c274`（文档修正）→ `bc14190`（移除旧 PySide6 GUI）→ `10674dd`（移除后复跑证据）
- 审计方式：全程只读；git 仅用 `rev-parse/show/log/ls-tree/cat-file/tag -l/diff/status/rev-list/bundle verify/bundle list-heads/clone/ls-files/grep`；未改源码/文档、未执行 git 写命令、未删仓库文件；未设置 `PUB_CACHE`。
- 审计时间基准：2026-12-01（仓库本地时间 +0800）。

## 任务 1 · 门槛 A 回滚点复核

### 1.1 标签 `backup/pre-gui-removal` —— PASS（附说明）

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" tag -l
& "C:\Program Files\Git\cmd\git.exe" rev-parse backup/pre-gui-removal
& "C:\Program Files\Git\cmd\git.exe" cat-file -t backup/pre-gui-removal
& "C:\Program Files\Git\cmd\git.exe" ls-tree -r --name-only backup/pre-gui-removal -- src/agent_workbench/ui/
& "C:\Program Files\Git\cmd\git.exe" ls-tree --name-only backup/pre-gui-removal src/agent_workbench/app.py
```

关键输出：

- 标签存在；指向 `ad6c274dba22f3a77fb84802dc060e5b07d24c10`（即 `ad6c274`）。
- `cat-file -t` 返回 `commit`，`show-ref` 中标签直接映射到 commit（无独立 tag 对象）→ **轻量标签**（非 annotated）。
- 该 commit 的父提交为 `c81dc5bbc442a8f8fd78eeac7ab89b100bb88684`。
- 标签树中 `src/agent_workbench/ui/` 仍有 27 个 `.py`（`__init__.py`、`main_window_v2.py`、`components.py`、`memory_center.py`、`topology_v2.py` … 共 27 个），`src/agent_workbench/app.py` 仍存在 → 确为「移除前状态」。

说明：标签打在 `ad6c274`（S7e 文档修正提交）上，而非 `c81dc5b`；它位于移除提交 `bc14190` 之前，语义上仍是移除前快照。

### 1.2 `.snapshots/pre-gui-removal.bundle` 文件级校验 —— PASS（文件与完整性）

命令：

```powershell
Get-Item .snapshots\pre-gui-removal.bundle | Select Length,LastWriteTime
& "C:\Program Files\Git\cmd\git.exe" bundle verify .snapshots/pre-gui-removal.bundle
& "C:\Program Files\Git\cmd\git.exe" bundle list-heads .snapshots/pre-gui-removal.bundle
```

关键输出：

- 文件大小 **19,510,936 B**（约 18.6 MiB），mtime 2026/12/1 07:02:22。
- `bundle verify`：`is okay`；`The bundle records a complete history.`；哈希算法 sha1。
- `list-heads` 共 7 个 ref：

| commit | ref |
|---|---|
| `ff25997fe67e17767e170ecaa470a155b92ae100` | `refs/heads/dumate/dumate` |
| `ad6c274dba22f3a77fb84802dc060e5b07d24c10` | `refs/heads/feature/flutter-migration` |
| `0a2d644fe958cea5eb685d80fac25b0fbda9524c` | `refs/heads/main` |
| `3151ef60b31ff9f02e61767f12a9be2a1d6e3af5` | `refs/remotes/origin/main` |
| `0a2d644fe958cea5eb685d80fac25b0fbda9524c` | `refs/tags/backup/pre-flutter-migration` |
| `ad6c274dba22f3a77fb84802dc060e5b07d24c10` | `refs/tags/backup/pre-gui-removal` |
| `ad6c274dba22f3a77fb84802dc060e5b07d24c10` | `HEAD` |

### 1.3 克隆 bundle 验证覆盖范围 —— **FAIL（未覆盖移除后状态）**

命令（克隆到本人 artifacts 临时目录，未触碰仓库）：

```powershell
& "C:\Program Files\Git\cmd\git.exe" clone G:\AgentWorkbench\.snapshots\pre-gui-removal.bundle `
  "<agent-workspace>\artifacts\closure-bundle-check"
cd <clone>
& "C:\Program Files\Git\cmd\git.exe" rev-parse HEAD
& "C:\Program Files\Git\cmd\git.exe" log --oneline -5
& "C:\Program Files\Git\cmd\git.exe" cat-file -t bc14190
& "C:\Program Files\Git\cmd\git.exe" cat-file -t 10674dd
& "C:\Program Files\Git\cmd\git.exe" rev-list --count HEAD
```

关键输出：

- 克隆后 HEAD = `ad6c274dba22f3a77fb84802dc060e5b07d24c10`。
- `log --oneline -5`：`ad6c274` → `c81dc5b` → `81e3e73` → `877e408` → `f53385c`。
- `cat-file -t bc14190`：`fatal: Not a valid object name bc14190`。
- `cat-file -t 10674dd`：`fatal: Not a valid object name 10674dd`。
- 提交计数：bundle 克隆 `58` 个；主分支 HEAD `60` 个；`ad6c274..HEAD` = `2` 个提交。

结论：bundle **不包含** `bc14190` 与 `10674dd`，即不覆盖移除后的两个提交；它只到移除前的 `ad6c274`。文档中「含全部迁移提交 / 全部 20+ 迁移提交」的表述与实测不符（见任务 4.2 / 4.6）。

### 1.4 离线回滚充分性判断 —— **有条件：仅够「回退到移除前旧 GUI」，不够「离线恢复当前移除后状态」**

- 能恢复的状态：从 bundle 克隆可完整还原 `ad6c274` 时的已跟踪文件与历史（含旧 `ui/` 27 个 `.py`、`app.py`、旧依赖声明），可用于撤销 GUI 移除、回到旧 PySide6 桌面版。
- 丢失/不覆盖的内容：
  1. **移除后两个提交** `bc14190`、`10674dd` 及其树（当前后端收口状态、移除后复跑证据）在 bundle 中不存在；远端推送又失败，这两个提交目前**仅存在于本机工作仓库**，无离线副本。
  2. 所有未跟踪/被忽略文件：`.venv/`、`build/`、`dist/`、`frontend/build/`、`frontend/.dart_tool/`、`artifacts/` 下未被 git 跟踪的日志与截图、`.snapshots/` 其他 bundle/zip、`__pycache__/` 等。
  3. reflog、stash、暂存区未提交改动（当前 `git status --short` 为空，工作树干净，故无未提交内容丢失）。
- 建议（放行前）：在 `10674dd` 重新生成一份 bundle（或网络恢复后 `git push -u origin feature/flutter-migration --tags`），使移除后状态也有离线/远端副本；现有 `pre-gui-removal.bundle` 定位应明确为「移除前旧 GUI 快照」，而非当前状态的完整备份。

## 任务 2 · 移除范围是否越界

### 2.1 删除文件清单与分类（`git diff --name-status c81dc5b..10674dd`）

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" diff --stat c81dc5b..10674dd
& "C:\Program Files\Git\cmd\git.exe" diff --name-status c81dc5b..10674dd
```

总计：88 文件变更，913 插入 / 16,476 删除。

**A. 旧 GUI 专属 —— PASS 范围内删除**

- 包入口：`src/agent_workbench/app.py`（192 行，D）。
- `src/agent_workbench/ui/` 27 个 `.py`（D）：`__init__.py`、`agent_config_dialog.py`、`bridge.py`、`codex_account_dialog.py`、`collaboration_builder_dialog.py`、`collaboration_dialog.py`、`components.py`、`design.py`、`dialogs.py`、`dialogs_v2.py`、`execution_status_bar.py`、`focus_window_v2.py`、`i18n.py`、`icons.py`、`main_window.py`、`main_window_v2.py`、`memory_center.py`、`memory_dialog.py`、`pages_v2.py`、`session_memory_archive.py`、`session_window.py`、`subscription_dialog.py`、`supervisor_dialog.py`、`task_dialogs.py`、`theme.py`、`topology_v2.py`、`web_account_dialog.py`。

**B. Qt 测试 —— PASS（10 个全部删除）**

`tests/test_chat_scroll.py`、`test_composer_stop.py`、`test_error_card_integration.py`、`test_error_card_ui.py`、`test_execution_status_bar.py`、`test_memory_acceptance.py`、`test_memory_center_ui.py`、`test_memory_interactions.py`、`test_new_agent_dialog_routes.py`、`test_workspace_ui.py`。

**C. Qt 验收/调试脚本与证据 —— PASS 范围内删除**

- `scripts/acceptance_p1_ui.py`（117 行，D）
- `docs/design/ui-v2/render_app_shots.py`（157 行，D，历史设计辅助脚本）
- `artifacts/migration/s7e/dbg_s7d.py`（33 行，D，调试脚本）
- `artifacts/migration/s7e/s7d_root/runtime/ui_probe.json`、`ui_ready.json`（D，旧运行探针证据）

**D. 文档 —— 无删除**：`docs/migration/*` 全部为 M（修改），无 D。

**E. 其他修改（非删除，供越界核对）**：`README.md`、`pyproject.toml`、`requirements.lock`、`packaging/AgentWorkbench.spec`、`start-gui.cmd`、`src/agent_workbench/__main__.py`、`tests/test_session_deletion.py`、`scripts/acceptance_ui_s7d_window.py`、`scripts/p0_verify.py`、`frontend/lib/windows/session_window.dart`、`frontend/windows/runner/flutter_window.cpp`，以及若干 `artifacts/migration/**` 证据新增/更新。

### 2.2 核心模块完整性 —— PASS（无核心模块被删）

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" diff --name-status c81dc5b..10674dd -- src/
& "C:\Program Files\Git\cmd\git.exe" ls-tree -r --name-only HEAD -- src/agent_workbench/
```

- `src/` 下删除项仅为 `app.py` + `ui/**` 27 个；`src/` 下修改项仅 `__main__.py` 一个。
- HEAD 各核心模块跟踪文件数（无删除）：

| 模块 | 文件数 | 模块 | 文件数 |
|---|---|---|---|
| adapters | 10 | runtime | 15 |
| api | 11 | security | 3 |
| application | 5 | storage | 6 |
| domain | 3 | tools | 5 |
| messaging | 2 | utils | 3 |
| providers | 6 | | |

- 包根保留：`__init__.py`、`__main__.py`、`config.py`、`mcp_client.py`、`mcp_server.py`、`server.py`、`web_profile_cli.py`；`app.py` 已移除。
- 未发现 api/、application/、adapters/、domain/、messaging/、providers/、runtime/、security/、storage/、tools/、utils/ 下有删除文件。**无越界删除。**

### 2.3 入口文件真实内容核对 —— PASS（入口全部指向后端/Flutter；附少量文档措辞残留）

| 文件 | 行号 | 实测内容 | 判定 |
|---|---|---|---|
| `src/agent_workbench/__main__.py` | 11 | `from agent_workbench.api.server import main`；13–14 行 `raise SystemExit(main())` | PASS |
| `pyproject.toml` | 10–18 | dependencies：pydantic-ai-slim / harness、aiosqlite、httpx、fastapi、uvicorn、websockets；**无 PySide6/qasync** | PASS |
| `pyproject.toml` | 30–31 | `[project.scripts]` `agent-workbench = "agent_workbench.api.server:main"` | PASS（diff 确认旧值 `agent_workbench.app:main` 已替换） |
| `requirements.lock` | 全文 | 无 `PySide6` / `qasync` / `shiboken` 命中；diff 显示删除 7 行：`PySide6==6.12.0`、`PySide6_Addons`、`PySide6_Essentials`、`PySide6_Pdf`、`PySide6_WebEngine`、`qasync==0.28.0`、`shiboken6==6.12.0` | PASS |
| `packaging/AgentWorkbench.spec` | 28 | `Analysis([os.path.join(SRC, "agent_workbench", "api", "server.py")], ...)`；diff 确认旧值 `app.py` 已替换 | PASS |
| `start-gui.cmd` | 7、14 | 启动 `frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe`（Flutter Release）；注释说明 shell 自行监管后端 `agent_workbench.api.server`；旧 `pythonw.exe -m agent_workbench` 启动方式已移除 | PASS |
| `README.md` | 31 | `Flutter 3.50（Windows 桌面外壳）+ FastAPI/asyncio 后端（独立进程，agent_workbench.api.server）`；全文无 `app:main` / `app.py` / PySide6 入口引用 | PASS（入口层面） |

文档措辞残留（非入口引用，不构成运行时风险）：

- `README.md:67` 目录说明仍写 `ui/  Qt 界面：会话、模型、协作拓扑、工具记录、托盘`，与 `ui/` 已删除的现状不符。
- `README.md:24`「关闭主窗口隐藏到托盘」、`README.md:53`「Web Agent（已接入 GUI…）」为旧 Qt 时代叙述，建议后续文档清理。

### 2.4 `test_session_deletion.py` 现状与 Qt 测试删除核对 —— PASS

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" ls-tree -r --name-only HEAD -- tests/
& "C:\Program Files\Git\cmd\git.exe" diff c81dc5b..10674dd -- tests/test_session_deletion.py
```

- 文件仍存在（M，非 D），保留 3 个后端用例，无任何 Qt 导入：
  1. `test_session_deletion`（`tests/test_session_deletion.py:16`，`@pytest.mark.parametrize("keep", [False, True])`，2 个参数化场景）
  2. `test_restart_completes_original_choice_and_cleans_routing`（`:89`）
  3. `test_pending_archive_protects_memory_after_storage_failure`（`:135`）
- 被删 Qt 用例：`test_delete_from_menu_closes_focus_window_and_exposes_archive`（旧版含 `from PySide6.QtWidgets import QApplication …`、`MainWindowV2`、`UiBridge` 等导入）。
- 任务 2.1 所列 10 个 Qt 测试文件确已全部删除；HEAD 下 `tests/` 剩 31 个跟踪文件，均为后端/集成/验收用例。

## 任务 3 · 残留运行时引用扫描

### 3.1 范围内 grep 结果 —— PASS（无运行时旧 UI/Qt 引用）

扫描范围：`src\`、`tests\`、`scripts\`、`packaging\`、`pyproject.toml`、`requirements.lock`、根目录 `*.cmd`；排除 `__pycache__` 与 `.venv`。

执行命令（PowerShell `Select-String`，大小写不敏感）：

```powershell
$pat = "PySide6|qasync|shiboken|agent_workbench\.ui|agent_workbench/app|agent_workbench\.app(?!lication)|app:main"
# 遍历 src/tests/scripts/packaging 下 .py/.ps1/.toml/.lock/.cmd/.spec/.json/.dart/.sh + 根配置文件
```

**精确模式命中总数：1**

| 文件:行号 | 命中内容 | 判定 |
|---|---|---|
| `src/agent_workbench/__main__.py:4` | 文档字符串：`removal this module launched the PySide6 window; that code is gone, so the …` | **注释/历史说明（docstring）**，非 import，非运行时引用 |

补充说明：

- 首轮宽口径正则曾出现 47 条命中，逐条核对全部为 `agent_workbench.application.*`（核心模块 `application`）的误匹配，与旧 `agent_workbench.app` 无关。
- 追加 Qt 符号扫描（`QApplication|QMainWindow|QtWidgets|QtCore|QtGui|QtTest|QTimer|QMessageBox|from .ui|import ui|app\.py`）：唯一命中 `tests/test_storage.py:389` —— 路径守卫测试中的字符串字面量 `"git diff -- src/app.py"`，非导入。
- `git grep HEAD`（排除 `docs/`）复核：当前跟踪源码/脚本中无 `app:main`、无 `agent_workbench.app` 导入；残留的 `agent_workbench.app` 字样仅出现在历史证据快照（`artifacts/acceptance/importtime*.txt`、`p0-verification.json`）与 s7e 独立复核报告（描述移除前旧状态）中，均为冻结文本，不可执行。

### 3.2 豁免范围核对

按判据允许忽略：`docs/design/**` 历史设计文档、`docs/migration/**` 历史记录与 CHANGELOG 类文档、`.git` 内部。上述范围内的 Qt 字样未计为运行时残留。

### 3.3 `src/agent_workbench/ui/` 目录现状 —— PASS（源码已删；陈旧 `.pyc` 未被跟踪且不可导入）

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" ls-tree -r --name-only HEAD -- src/agent_workbench/ui/
& "C:\Program Files\Git\cmd\git.exe" ls-files src/agent_workbench/ui/
& "C:\Program Files\Git\cmd\git.exe" check-ignore -v src/agent_workbench/ui/__pycache__/components.cpython-312.pyc
Get-ChildItem -Recurse src\agent_workbench\ui
```

- HEAD 树中 `ui/` 下**无任何跟踪文件**；磁盘上仅存 `src/agent_workbench/ui/__pycache__/`，含 16 个陈旧 `.cpython-312.pyc`（`components`、`main_window_v2`、`memory_center`、`topology_v2` 等），无对应 `.py` 源码。
- `.pyc` **未被 git 跟踪**（`ls-files` 为空）；被 `.gitignore:2` 的 `__pycache__/` 规则忽略（`check-ignore -v` 命中该规则）。
- 可导入性实证（`.venv\Scripts\python.exe`，仅导入级）：
  - `importlib.util.find_spec('agent_workbench.ui')` → namespace spec，`loader=None`；
  - `find_spec('agent_workbench.ui.bridge')` → `None`；`find_spec('agent_workbench.ui.main_window_v2')` → `None`；
  - `import agent_workbench.ui.bridge` → `ModuleNotFoundError: No module named 'agent_workbench.ui.bridge'`（exit=1）。
- 依据：CPython `FileFinder` 对常规包要求同目录 `.py` 源码（或合法的 sourceless 顶层布局）；`__pycache__` 下孤立 `.pyc` 在源码缺失时不会被注册为可导入模块，且 `ui/__init__.py` 已不存在，该目录连常规包都不构成。结论：陈旧 `.pyc` 不会被 Python 导入，仅属磁盘清理项。

### 3.4 venv 实况 —— **部分 FAIL（功能 Qt 已卸，但残留空壳目录；裸 `import PySide6` 不抛 ModuleNotFoundError）**

命令：

```powershell
.\.venv\Scripts\python.exe -m pip list
.\.venv\Scripts\python.exe -c "import PySide6"
.\.venv\Scripts\python.exe -c "import qasync"
.\.venv\Scripts\python.exe -c "import shiboken6"
.\.venv\Scripts\python.exe -c "from PySide6.QtWidgets import QApplication"
.\.venv\Scripts\python.exe -c "from qasync import QEventLoop"
```

- `pip list` 中**无** PySide6 / qasync / shiboken6 / PyQt 的包元数据（无 dist-info）。
- 但 `site-packages` 下残留三个空壳目录（卸载后未清干净）：

| 目录 | 磁盘体积 | 残留内容 |
|---|---|---|
| `.venv\Lib\site-packages\PySide6\` | 7,063 B | 空 `include/lib/plugins/qml/support` 子目录 + `__pycache__` 陈旧 `.pyc`，无 `__init__.py`、无 Qt 绑定 |
| `.venv\Lib\site-packages\qasync\` | 65,558 B | 仅 `__pycache__/*.pyc`（`__init__/_common/_unix/_windows`），无 `.py` 源码 |
| `.venv\Lib\site-packages\shiboken6\` | 689 B | `include/lib/cmake` 空目录 + `__pycache__` 陈旧 `.pyc` |

- 实测：
  - 裸 `import PySide6` / `import qasync` / `import shiboken6` **均 exit=0、不抛 ModuleNotFoundError** —— 三者被解析为 PEP 420 命名空间空壳（`loader=None`、`__file__=None`）。这与「预期 ModuleNotFoundError」的判据**不符**。
  - 真实子模块不可用：`from PySide6.QtWidgets import QApplication` → `ModuleNotFoundError: No module named 'PySide6.QtWidgets'`（exit=1）；`from qasync import QEventLoop` → `ImportError: cannot import name 'QEventLoop' from 'qasync' (unknown location)`（exit=1）。
- 判定：运行时已无法使用任何 Qt 功能；但残留空壳目录使顶层 import 静默成功，建议手动删除这三个目录以达到干净状态。venv 本身被 gitignore，不影响仓库跟踪。

### 3.5 动态加载旧 UI 路径扫描 —— PASS（0 命中）

命令：

```powershell
Get-ChildItem src -Recurse -File -Filter *.py |
  Select-String -Pattern "import_module|__import__|entry_points|importlib"
```

- `src/` 下命中 **0** 条：不存在按模块名动态加载旧 UI 的路径。
- 附注：`scripts/p0_verify.py:77` 使用 `__import__`，但位于验收脚本而非 `src/`，且目标模块为 `agent_workbench.api.server` / `application.service` / `adapters.registry` / `runtime.manager`（后端模块清单，见该文件 70–75 行）。

### 3.6 后端入口导入级验证 —— PASS

命令（仅导入，未启动长驻服务）：

```powershell
.\.venv\Scripts\python.exe -c "import agent_workbench.api.server as s; print(s.__file__, callable(getattr(s,'main',None)))"
.\.venv\Scripts\python.exe -c "import importlib.util; print(importlib.util.find_spec('agent_workbench.app'))"
```

- `agent_workbench.api.server` 导入成功；`__file__ = G:\AgentWorkbench\src\agent_workbench\api\server.py`；`main` 可调用（True）。
- `agent_workbench.app` → `None`（不可解析）。

## 任务 4 · 门槛 B 文档修正抽查

### 4.1 `docs/migration/01-FEATURE-INVENTORY.md` —— PASS

命令：

```powershell
Select-String -Path docs\migration\01-FEATURE-INVENTORY.md -Pattern '^\| [A-Z]\d+-\d+'
Select-String -Path docs\migration\01-FEATURE-INVENTORY.md -Pattern "N/A"
```

- 行 165：`后端能力 22 项；前端功能 70 项（B1–B9）+ 日志 8 项。`（旧「68 项」已改为 70）。
- 行 170：`70 项功能：**69 通过 / 1 DEFERRED（B8-09）**（全表无 N/A 条目），全部可交付项已通过真实桌面验收。`
- 按 `^\| [A-Z]\d+-\d+` 自重数表格条目：**70 行 = 69 ✅ + 1 DEFERRED**；`N/A=0`、`WIP=0`。
- 全文 `N/A` 仅出现在行 3 状态图例定义与行 170「无 N/A 条目」声明中，无实际 N/A 状态条目。

### 4.2 `docs/migration/MIGRATION-STATE.md` —— **部分 FAIL（统计口径两处不符 + 陈旧叙述残留）**

- 行 52：`清单 70 项 **69 ✅ / 1 DEFERRED（B8-09）**` —— 已更新，PASS。对照 `c81dc5b` 旧版同行：原为 `68 ✅ / 1 WIP（B8-09）/ 1 N/A`、`app.so 7,635,928 B`。
- 行 62：`实际 70 项：69 ✅ / 1 DEFERRED（B8-09）` —— 清单口径已更新，PASS。对照 `c81dc5b` 旧版同行：原为 `33 MIGRATED、23 PARTIAL、13 MISSING、1 N_A`。
- 行 33：`现有 UI：src/agent_workbench/ui/ 27 个 .py 文件、13,312 行 PySide6 代码 …【2026-12-01 已移除】` —— ui 文件数 27，与标签树实测一致，PASS。
- 行 31 / 行 52：已登记回滚点 `backup/pre-gui-removal`（`ad6c274`）与 bundle，PASS。
- 行 26 r11 修订条款：B8-09 延期交付、实现/方法通道/`AW_SESSION_WINDOWS` 开关保留、默认禁用、不计入 r11 门槛 —— 与用户决定及 `01-FEATURE-INVENTORY.md:171`、`07-TEST-ACCEPTANCE.md:65` 一致，PASS。

**FAIL / 残留项：**

1. **行 62 移除后 pytest 数字与实测日志不符**：文档写「移除旧 GUI 后为 **241** passed / 1 skipped，删掉的 **89** 条」；实测 `artifacts/migration/s7e/pytest-after-removal.log` 尾行为 `246 passed, 1 skipped in 143.51s`（即减少 84 条）。`07-TEST-ACCEPTANCE.md:62` 与 `08-ROLLBACK.md:62` 均记 246，STATE 此处 241/89 为陈旧错误数字。
2. **陈旧叙述未清理**：行 61 标题仍为「S7 现状（未完成，不可移除旧 GUI）」；行 73 结论仍写「旧 GUI（`src/agent_workbench/ui/`）与 PySide6/qasync 依赖必须保留；B8-09 交付前不得移除」—— 与已完成移除（`bc14190`）的现状矛盾。
3. **bundle 覆盖范围表述夸大**：行 31 称 `.snapshots/pre-gui-removal.bundle`「含全部迁移提交」；实测 bundle 止于 `ad6c274`，缺 `bc14190`、`10674dd` 两个提交（见 1.3）。
4. 行 35 仍描述「现由 `ui/bridge.py`（Qt Signal）消费」的旧机制，属历史背景叙述，建议标注为迁移前状态。

### 4.3 `docs/migration/07-TEST-ACCEPTANCE.md` —— **部分 FAIL（crash_repro 两处字段与证据 JSON 颠倒）**

- **`acceptance_lifecycle.py` 悬空引用 —— PASS**：当前 07 文档全文无 `acceptance_lifecycle.py` / `lifecycle` 脚本引用；生命周期行（行 12）引用 `scripts/acceptance_api_s1.py`、`scripts/acceptance_api_s3.py`，两文件实测均存在（`Test-Path = True`）。`06-ISSUES.md:186` 保留了「旧文档登记过不存在的 `acceptance_lifecycle.py`」的历史问题记录。
- **app.so 体积 —— PASS**：行 52 / 57 / 59 记 `7,685,080 B`；实测 `frontend\build\windows\app.so` 与 `frontend\build\windows\x64\runner\Release\data\app.so` 均为 **7,685,080 B**，mtime 2026/12/1 06:26:32，与行 57「06:26:32」一致。
- **ISSUE-021 → ISSUE-022 编号 —— PASS**：07 文档内 `ISSUE-021` 命中 0；崩溃相关引用均为 ISSUE-022（行 56、62、65）。其余文档中的 ISSUE-021 命中为合法历史记录：`06-ISSUES.md:159`（闪屏括号编译错误，确为 ISSUE-021）、`05-FILE-CHANGES.md:222` 与 `02-PROGRESS.md:198`（编号更正变更记录）、`MIGRATION-STATE.md:66`（指向 ISSUE-021 闪屏修复，与 06 文档一致）。
- **`0xC0000005` 复现表述 —— FAIL**：
  - 文档行 56：`该次 crash_repro 为 second_window_seen=true / crashed=false / reproduced=false`。
  - 证据 `artifacts/migration/s7d/window_result.json`（已被 git 跟踪，HEAD 版本与磁盘一致）`crash_repro` 实测：

    ```json
    "crash_repro": {
      "second_window_seen": false,
      "crashed": true,
      "exit_code": 3221225477,
      "exit_code_hex": "0xc0000005",
      "reproduced": false
    }
    ```

  - 对照：`reproduced=false`、`0xC0000005` 一致；但 `second_window_seen`（文档 true / JSON **false**）与 `crashed`（文档 false / JSON **true**）两处字段颠倒。
- 其他引用证据存在性：`artifacts/migration/s7c/tray_result.json`、`artifacts/migration/s7e/s5-after/s5_ui_result.json`、`artifacts/migration/s7b3/printwindow_result.json` 均存在。

### 4.4 `artifacts/migration/s7e/regression.json` —— PASS

命令：

```powershell
& "C:\Program Files\Git\cmd\git.exe" ls-files artifacts/migration/s7e/
```

- 已被 git 跟踪（`ls-files` 含 `regression.json`）。
- `head_at_run = "c81dc5b"`（行 5），与记录的移除前基线一致。
- 记录数字与现状日志核对：

| 检查项 | regression.json 记录 | 实测证据 | 判定 |
|---|---|---|---|
| pytest | 330 passed, 1 skipped（行 8） | `pytest.log` 尾行 `330 passed, 1 skipped in 211.60s` | PASS |
| flutter analyze | 0 error, 0 warning, 49 info（行 9） | `analyze.log` 实测 0 / 0 / 49（见 4.5） | PASS |
| flutter test | 4/4 passed（行 10） | `flutter_test.log` 尾行 `+4: All tests passed!` | PASS |
| build release | app.so 7,685,080 B（行 11） | 磁盘 app.so 7,685,080 B | PASS |

- 说明：该 JSON 明确标注 scope 为「移除前全量回归」，330 为移除前数字；移除后 246 由 `pytest-after-removal.log` 单独记录，两者口径不同，不构成矛盾。

### 4.5 `artifacts/migration/s7e/analyze.log` —— PASS（内容），附两点说明

命令：

```powershell
(Get-Item artifacts\migration\s7e\analyze.log).LastWriteTime
Select-String -Path artifacts\migration\s7e\analyze.log -Pattern "error -|warning -|info -"
```

- 内容统计：**0 error / 0 warning / 49 info**；末行 `49 issues found. (ran in 2.5s)`，与 regression.json 行 9 一致。
- 修改时间：2026/12/1 **07:02:05**；HEAD `10674dd` 提交时间 2026-12-01 07:13:23 —— 同一天，但**早于** HEAD 提交时间（与 regression.json 行 9「regenerated at HEAD 07:02:05」的表述对照，07:02:05 实际对应 `ad6c274` 时段，非 `10674dd`）。
- 该文件未被 git 跟踪（`ls-files` 不含，属忽略的日志产物）；作为证据留在工作树，复核时以磁盘内容为准。

### 4.6 `docs/migration/08-ROLLBACK.md` §5 —— PASS（待办如实记录），附覆盖范围表述问题

行 66 原文（逐字摘录）：

> `feature/flutter-migration` 仍未推送到 `origin`：本机访问 `github.com:443` 走代理 `127.0.0.1` 不通（`Failed to connect`）。网络恢复后执行 `git push -u origin feature/flutter-migration --tags`，使远端同时具备分支与两个备份标签。当前离线冗余为 `.snapshots/pre-gui-removal.bundle`（完整历史）。

- 远端推送失败的现象、代理地址、恢复命令均如实登记，PASS。
- 问题：句末「完整历史」与实测不符 —— bundle 缺移除后 2 个提交（见 1.3）；同文件行 12 亦称 bundle「含全部 20+ 迁移提交与标签」，建议改为「移除前（`ad6c274`）完整历史」。
- 旁证：行 10 引用的回滚点 `feature/flutter-migration@b2c6075`，`git cat-file -t b2c6075` = `commit`，存在有效。

## 汇总

### PASS 项

- 标签 `backup/pre-gui-removal` 存在、轻量、指向移除前 `ad6c274`，树中旧 `ui/` 与 `app.py` 俱在。
- bundle 文件完整可校验（verify okay、完整历史、7 refs、19,510,936 B）。
- 移除范围未越界：核心 11 个模块零删除；`src/` 仅删 `app.py` + `ui/**`，仅改 `__main__.py`。
- 入口全部收口到 `agent_workbench.api.server:main` / Flutter Release；pyproject、lock、spec、cmd 旧入口与 Qt 依赖声明均已移除。
- 10 个 Qt 测试删除；`test_session_deletion.py` 保留 3 个纯后端用例。
- 运行时扫描：`src/` 无旧 UI/Qt import、无动态加载路径；后端入口导入成功；旧 `app` 不可解析。
- 清单口径 70 = 69 ✅ + 1 DEFERRED，无 N/A；regression.json 已跟踪且数字与日志一致；analyze.log 0/0/49；app.so 体积一致；远端推送失败待办已如实记录。

### FAIL / 需跟进项

1. **bundle 未覆盖移除后状态（门槛 A 实质缺口）**：bundle 与克隆 HEAD 均止于 `ad6c274`，`bc14190`、`10674dd` 不在其中；远端又推送失败，当前移除后状态仅有本机一份离线/远端副本。建议在 `10674dd` 重新出 bundle 或恢复推送后再放行。
2. **`MIGRATION-STATE.md:62` 移除后测试数错误**：记 241 passed / 删 89，实测日志为 246 passed / 1 skipped（删 84）。
3. **`07-TEST-ACCEPTANCE.md:56` crash_repro 字段颠倒**：`second_window_seen`、`crashed` 与 `window_result.json` 实测值相反。
4. **venv 残留 Qt 空壳目录**：`site-packages/PySide6|qasync|shiboken6` 未清，裸 import 静默成功（虽子模块不可用）；预期的 ModuleNotFoundError 未出现。
5. **文档陈旧/夸大表述**：STATE 行 61/73「不可移除旧 GUI / 必须保留」叙述与现状矛盾；STATE 行 31、08 行 12/66 称 bundle「含全部迁移提交/完整历史」；README 行 67 目录说明仍列 Qt `ui/`。

### 审计产物路径

- 本 findings：`<agent-workspace>\artifacts\closure-review-findings.md`
- bundle 克隆复核目录：`<agent-workspace>\artifacts\closure-bundle-check\`（只读复核用，可在审计结束后删除）
