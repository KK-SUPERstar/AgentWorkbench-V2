# 06 · 问题修复记录

> 编号 `ISSUE-xxx`；每条记录现象、根因、修复、验证、关联提交。未解决项标注 `OPEN`。

## ISSUE-001 Flutter SDK 首次运行 `git fetch --tags` 失败（已规避）

- 现象：`flutter --version` 报 `Command exited with code 128: fetch --tags`，`Connection was reset`（访问 github.com）。
- 根因：Flutter 工具启动时校验版本会尝试拉取 tags，本机到 GitHub 连接被重置。
- 影响：仅提示，版本号/引擎/Dart 正常；不影响 `flutter doctor`、`flutter pub get`（pub.dev 可达）与 Windows 桌面构建。
- 处理：使用官方 stable zip（3.50.1）本地安装，不依赖 flutter 的 git 远程；构建时不再检查远端。
- 验证：`flutter --version` 输出 Framework/Engine/Tools 完整；`flutter doctor` 五项通过。
- 提交：S0。

## ISSUE-002 git-bash `/tmp` 与 Windows Python 路径不一致

- 现象：curl 写入 `/tmp/x.json`，Windows Python `open('/tmp/x.json')` FileNotFoundError。
- 根因：MSYS `/tmp` 映射到 MSYS 根，Windows 原生 Python 不识别。
- 处理：统一使用 `C:/Users/admin/AppData/Local/Temp` 作为临时目录。
- 提交：S0。

## ISSUE-003 系统 Python 为 3.13，项目要求 3.12

- 现象：直接 `python` 可能使用 3.13，与 `pyproject` 约束不符且缺依赖。
- 处理：所有后端命令显式使用 `.venv/Scripts/python.exe`；新增脚本内固定该解释器。
- 提交：S0。

## ISSUE-004 截图出现纯白窗口（已定位，非缺陷）

- 现象：S2 首轮 `/system/shutdown` 验收截图与两次 `PrintWindow`/屏幕截图均为纯白，但 `ui_ready.json` 已写入且会话 20 条。
- 排查：枚举子窗口确认 `FLUTTERVIEW` 存在且 1424×861；改用最小渲染探针（红屏 + SMOKE）可正常渲染，排除引擎/GPU/机器问题；随后对同一构建再次截图，`printwindow.png` 从 11,688 字节变为 116,915 字节，像素采样得到 `#111A2B`（侧栏）与 `#0B1220`（画布）。
- 根因：截图动作发生在首帧实际呈现之前（窗口已创建、Dart 已跑完初始化，但首帧尚未合成到窗口表面）。
- 修复：验收脚本改为等待 `ui_ready.json` 中 `sessions_loaded=true` 后再延时 3s 截图，并对窗口执行 `SetWindowPos TOPMOST` 后取图。
- 验证：`artifacts/migration/s2/capture_diag/printwindow.png` 显示完整界面（导航、20 会话、顶栏状态灯、消息流、Composer）。
- 备注：`FLUTTER_ENGINE_SWITCHES` 在 Windows 嵌入层不生效（日志仍打印 Impeller），不再作为排查手段。

## ISSUE-005 `AppExitResponse` 不属于 flutter/services

- 现象：`AppLifecycleListener(onExitRequested:)` 中使用 `AppExitResponse.exit` 报未定义。
- 根因：该类型位于 `dart:ui`（`ui.AppExitResponse`），Flutter 3.50 不再经 `package:flutter/services.dart` 导出。
- 修复：`import 'dart:ui' as ui;` 并使用 `ui.AppExitResponse.exit`。

## ISSUE-006 `--parent-pid` 传入 null 导致后端启动失败

- 现象：自测报 `argument --parent-pid: invalid int value: 'null'`。
- 根因：`BackendSupervisor` 内的实例 getter `pid`（后端进程 pid，初始为 null）遮蔽了 `dart:io` 顶层 `pid`（当前 UI 进程）。
- 修复：getter 改名 `backendPid`，`start()` 内使用 `dart:io` 的 `pid` 作为父进程。

## ISSUE-007 `_ShellState` 重复 `dispose()` 导致构建失败

- 现象：`flutter build windows` 报 `Build process failed`。
- 根因：追加首帧标记时新增了一个 `dispose()`，与已有的 `_searchController.dispose()` 方法重复。
- 修复：合并为单一 `dispose()`（移除监听 + 释放控制器 + super）。

## ISSUE-008 工具成功后状态栏仍显示"工具执行中"

- 现象：`list_files` 卡片显示 `success`、耗时 252ms，但底部状态栏仍是"工具执行中 · list_files"，计数"工具 0/1"。
- 根因：`LiveTool.finished` 只认 `completed/failed/denied/cancelled`，而后端工具成功状态是 `success`。
- 修复：`finished` 改为"状态不在 running/pending/queued 即结束"，`failed` 覆盖 failed/denied/timeout/error。
- 验证：重跑 `acceptance_ui_s3.ps1`，截图状态栏恢复为"空闲"，工具计数 1/1。

## ISSUE-009 页面在 api 就绪前加载导致空数据

- 现象：S4 首次逐页截图时侧栏 4 个会话正常，但任务页显示 0 个任务、拓扑页为空、监督/记忆/设置为空态。
- 根因：页面随 Shell 首帧在 `IndexedStack` 中构建，`initState` 调用 `_load()` 时 `AppStore.api` 仍为 null（`boot()` 未完成），`_load()` 直接 return 且不再重试。
- 修复：五个页面监听 store，在 `api != null` 后重新加载一次（`_bootLoaded` 幂等标记）；拓扑页在 `_layoutReady == false` 且 api 就绪时补加载。
- 验证：重跑 `acceptance_ui_s4.ps1`，任务 2 个、预算条 4 项、拓扑 4 节点/1 边、记忆 4 空间/1 条目、设置守卫与运行时均真实渲染。

## ISSUE-010 屏幕捕获在虚拟桌面白屏

- 现象：`CopyFromScreen` 与 `PrintWindow` 均得到纯色图（11–17KB），但 `ui_ready.json` 显示 sessions=4、Debug 构建 widget 树 712KB。
- 分析：窗口与 Flutter 内容存在，屏幕/DWM 捕获拿不到合成结果；Release 构建下 `rootElement` 诊断字段恒为 0（AOT 下该调试属性不可用），曾误判为白屏。
- 修复：新增 `--capture=<dir>` 测试钩子，用 `RepaintBoundary.toImage(pixelRatio:1)` 读回真实渲染像素并写 `pageN.png/json`；验收改用它（59–84KB，内容正确）。
- 验证：`artifacts/migration/s4/capture/page1..5.png`。

## ISSUE-011 任务页默认选中无预算任务

- 现象：任务页默认选中协作自动创建的 `S4 topology check`（budget 仅 `max_deliveries`），详情显示“未设置预算”，预算条无法在截图验收。
- 根因：默认选中逻辑只判断 `budget` 非空，协作任务带 `max_deliveries` 也满足。
- 修复：默认优先选择包含 `max_tokens/max_model_calls/max_tool_calls/max_wall_seconds` 的任务。
- 验证：截图显示 `S4 task with budget` 与 4 条预算进度（0/200000、0/100、0/3600、0/100）。

## ISSUE-012 订阅创建返回 400“订阅来源必须是同一协作中的其他会话”

- 现象：S5 验收 phase 3 `POST /sessions/{alpha}/subscriptions` 返回 400 `invalid_request`。
- 根因：验收脚本把订阅者自身（S5 alpha）同时作为 `source_session_ids`，而服务端要求来源是同一协作内、有指向订阅者入边的**其他**会话。
- 修复：脚本改用 S5 beta 作为来源；创建订阅前先把协作置为 paused，满足“只能订阅进行中或暂停的协作”。
- 验证：`subscription_created/disabled/deleted` 均为 true。

## ISSUE-013 模型探测在假服务下工具调用检查失败

- 现象：`POST /models/probe` 返回 `ok=false`，工具调用检查为“模型未发起 probe_echo 工具调用”。
- 根因：`providers/probe.py` 要求模型真实发起 `probe_echo(value=P0)` 调用；原 `fake_openai_stream.py` 只识别 `TOOL`→`list_files`，且对任意 model_id 都正常应答，错误返回检查也无法通过。
- 修复：假服务识别 `probe_echo` 返回对应 tool_calls，并对 `__agent_workbench_invalid_model__` 返回 404。
- 验证：`model_probe_ok=true`、3 项检查全通过、`capabilities` 返回。

## ISSUE-014 PowerShell 验收脚本因中文字符串解析失败

- 现象：`acceptance_ui_s5.ps1` 报 `UnexpectedToken`（第 242 行），脚本未执行，输出仍是上一轮的结果 JSON。
- 根因：脚本为 UTF-8 无 BOM，PowerShell 5.1 按 GBK 解析；新增的中文比较串（“文本流”“工具调用”）被截断为非法 token。
- 修复：改为按 `checks` 顺序索引取值，脚本保持纯 ASCII（`grep -P '[^\x00-\x7F]'` 计数为 0）。
- 验证：`run_exit=0`，`s5_ui_result.json` ok=true。

## ISSUE-015 8 个对话框截图互相覆盖

- 现象：首轮验收 `artifacts/migration/s5/capture/` 只剩最后一张 `page0.png`，无法逐对话框复核。
- 根因：`--capture` 目录固定，每次启动写同名 `page0.png` 并删除旧文件。
- 修复：`Start-Ui` 为每个对话框建 `capture/<dialog>/` 子目录，`Wait-Capture` 增加目录参数。
- 验证：`capture/{model,agent,new_session,collaboration,subscription,accounts,memory_archive,session_delete}/page0.png` 各自存在（64–90KB），逐张核对内容正确。

## ISSUE-016 前后端共写同一 JSONL 导致行交错与丢失

- 现象：S6 首轮 UI 验收中 `comm.log` 同时含 ui 与 backend 行，后端仅留下 `/system/health`，UI 的 `/sessions` 响应行缺失；文件末尾出现被截断的半行 JSON。
- 排查：对照前端 `http_response 200` 与后端 `/system/logs/comm`，确认请求已成功处理；同一 root 读取两侧行后定位为两进程 append 同一文件。
- 根因：Windows 上两个独立文件句柄追加写同一文件时 `WriteFile` 非行级原子，写入会落在另一进程行中间。
- 修复：前端改写 `<category>.ui.log`（与后端 `<category>.log` 同目录），`LogHub.tail()` 合并两侧按 `ts` 排序；`/system/logs/*`、trace 聚合与验收脚本同步。
- 验证：重跑 S6 两侧验收均 ok=true，`comm.log` 无截断行，UI 与后端记录通过同一 trace 关联 36 条。
- 关联：ADR-011。

## 待观察（OPEN）

- Flutter Windows 首版构建需下载 `download.flutter.io` 引擎产物，若网络受限需配置镜像（`FLUTTER_STORAGE_BASE_URL`）。S2 验证。

## ISSUE-017 Flutter 工具链遥测文件权限拒绝导致二次崩溃

- 现象：`flutter doctor` / `flutter build` 启动即抛 `FileSystemException: Failed to set file modification time, path=...\.dart-tool\dart-flutter-telemetry-session.json (拒绝访问)`，真实错误被栈覆盖。
- 根因：`%APPDATA%\.dart-tool` 下遥测会话文件不可写；工具在错误路径上再次触发遥测写入并崩溃。
- 修复：运行 Flutter 工具时把 `APPDATA` 指向可写临时目录，并设 `FLUTTER_SUPPRESS_ANALYTICS=true`。
- 验证：`flutter doctor` 正常输出（Visual Studio Community 2026 18.12.1 ✓），`flutter analyze` 无 error/warning。

## ISSUE-018 MSBuild ZERO_CHECK FileTracker 崩溃（**结论已推翻，非工具链故障**）

- 原记录：`flutter build windows --release` 在 `ZERO_CHECK.vcxproj` 报 `MSB4018 System.IndexOutOfRangeException`（`FileTracker.FileIsUnderNormalizedPath`），被归因为「VS2026 18 + CMake 4.3.1 工具链故障」。
- **真实根因（2026-12-01 复测）**，三层，全部是运行环境问题：
  1. **PATH 被裁剪**：本会话 `PATH` 只有 1,598 字符的 connector/sandbox 目录，缺 `C:\Windows\System32` 与 Git。于是 `flutter.bat` 报 `'WHERE' is not recognized` / `Unable to find git in your PATH`，`tool_backend.bat` 子进程用 cmd 以 GBK 输出中文错误，Dart 工具按 UTF-8 解码抛 `FormatException: Unexpected extension byte`，进程 exit 255——这就是「tool_backend 静默退出、不产出 app.so」的真相。
  2. **kernel 缓存陈旧**：`frontend/.dart_tool/flutter_build` 331 MB，与源码/引擎版本错配，触发 SDK 自身错误（`SatelliteWindowControllerWin32.notifyListeners` 未定义）。用最小工程 `flutter create aw_probe && flutter build windows --release` 47.2 s 成功，证明工具链本身可用（ZERO_CHECK 仅 warning MSB8029）。
  3. **pub 缓存指向半空临时目录**：`package_config.json` 指向 `%TEMP%\aw-pub-cache`（仅 29 个包，缺 `http-1.6.0`、`web_socket_channel-3.0.3`），导致 `Method not found: 'get'`。
- 修复：命令前补 `PATH="C:\Program Files\Git\cmd;C:\Windows\System32;C:\Windows;…"`；删除 `frontend/.dart_tool/flutter_build`；`Remove-Item Env:PUB_CACHE` 后 `flutter pub get --offline` 指向全局 `%LOCALAPPDATA%\Pub\Cache`（299 个包）。
- 验证：`flutter build windows --release` 一次成功（33.3 s，`√ Built …\agent_workbench_ui.exe`，EXIT=0），`app.so` 7,635,928 B（05:11:53）。
- **不再需要换机/CI**：该结论已作废。

## ISSUE-019 托盘/多窗口插件改为 nativeapi 架构，无法按常规插件注册（**托盘已用自研解决**）

- 现象：`tray_manager` 0.9.1 与 `window_manager` 0.7.1 解析成功，但包内没有 `windows/` 原生目录，`generated_plugins.cmake` 插件列表为空，构建不产出插件 DLL。
- 根因：两包改用 `nativeapi`/`nativeapi_flutter` 运行时方案，不再提供传统 CMake 原生插件工程。
- 处置（2026-12-01）：**放弃插件，改为 runner 内 Win32 自研**。
  - 托盘：`frontend/windows/runner/tray_icon.{h,cpp}`（`Shell_NotifyIconW` + `NOTIFYICONDATAW`，回调 `WM_APP+101`，菜单 40001 显示 / 40002 退出，`%LOCALAPPDATA%\AgentWorkbench\tray_hint_shown` 控制提示仅一次）。
  - 多窗口：`session_window.{h,cpp}` + `flutter_window` 的 `agent_workbench/windows` 方法通道（见 ISSUE-022）。
  - 源文件保持纯 ASCII（中文以 `\uXXXX` 转义），否则 MSVC 在代码页 936 下按 GBK 解析触发 `C4819`（被当作错误）+ `C2001 字符串字面量中的换行符`。
- 验收：`scripts/acceptance_ui_s7c_tray.py` → `artifacts/migration/s7c/tray_result.json` `ok=true`。

## ISSUE-020 `app.so` 无法重新生成（**已解决，根因同 ISSUE-018**）

- 原记录：源码改动后 `flutter build` 失败（ZERO_CHECK），`flutter assemble` / `tool_backend.bat` / 直接 `dart tool_backend.dart` 均静默退出、不产出 `app.so`，据此判断「Dart 改动无法进产物」。
- **真实根因**：与 ISSUE-018 同源——PATH 缺 Git/System32 使 `tool_backend` 的子进程失败，GBK 输出被按 UTF-8 解码后 exit 255；叠加 `.dart_tool/flutter_build` 陈旧缓存与 pub 缓存硬编码到 `%TEMP%`。
- 修复后 `flutter build windows --release` 33.3 s 成功：`app.so` 7,357,400 B → **7,635,928 B**（05:11:53），exe 91,136 B（05:11:56）。
- 验证：新产物跑通 `scripts/acceptance_ui_s7b.py`（4 页 `ok=true`，36,200/37,537/43,564/64,662 B，`ui_exit_code=0`，`backend_removed=true`）与 B2-02 真实桌面复验（`artifacts/migration/s7b3/capture/printwindow.png`，61,489 B）。
- 复现要点：构建命令必须带 `PATH`（Git cmd + System32 + Windows）、`APPDATA` 指向可写临时目录、`FLUTTER_SUPPRESS_ANALYTICS=true`，且**不要设置 `PUB_CACHE`**。

## ISSUE-021 启动闪屏容器引入括号错误导致 kernel 编译失败

- 现象：`Target kernel_snapshot_program failed: lib/ui/shell.dart(257,33): Can't find ')' to match '('`。
- 根因：S7b 把 `body: Row(...)` 包成 `Stack` 时少补一个 `)`（`flutter analyze` 未能及时暴露，直到 assemble 才报）。
- 修复：补齐 `Focus` 的闭合括号（`shell.dart` build 结尾）。
- 验证：`flutter analyze` 无 error；`flutter test` 4/4 通过。

## ISSUE-022 第二个 Flutter 引擎间歇性 0xC0000005（B8-09 阻塞项，已加开关）

- 现象：`AW_SESSION_WINDOWS=1` 打开第二个会话窗口后，进程在数秒内以 `0xC0000005`（Access Violation，退出码 -1073741819 = `0xC0000005`）退出；5 次复现中 3 次崩溃、2 次存活（约 60 s 内未崩），属竞态型故障。
- 范围确认：
  - 崩溃发生在**第二窗口创建成功之后**（`runtime/window_ready.json` 已写出、终端可枚举到 2 个 `FLUTTER_RUNNER_WIN32_WINDOW` 窗口、标题为 `<会话名> - AgentWorkbench`）。
  - 换成最小入口 `minimalSessionMain`（只渲染一个 Text，不碰 store/后端/网络）仍然崩溃 → 与 Dart 业务代码无关。
  - 关闭 Impeller（`AW_SESSION_IMPELLER=0`）、切 `UIThreadPolicy::RunOnSeparateThread` 均未消除，说明不是渲染后端或线程策略单点。
  - 原生面包屑（`AW_SESSION_TRACE=1` → `%TEMP%\aw_session_trace.log`）显示 `on_create_begin → controller_created → on_create_end`，之后无 `on_destroy_*`，崩溃发生在引擎/视图存活期，而非我们的销毁路径。
- 处置：能力开关化。`flutter_window.cpp` 的 `SessionWindowsEnabled()` 只认 `AW_SESSION_WINDOWS=1`；默认构建 `openSession` 直接返回 `unsupported`，Dart 侧通过 `supportsSessionWindows` 隐藏入口按钮，**默认产物不会走到该路径**。
- 验收（默认路径安全）：`scripts/acceptance_ui_s7d_window.py` → `artifacts/migration/s7d/window_result.json`，`gated.ok=true`：probe 收到 `PlatformException(unsupported, …)`、窗口数 1、进程存活、`ui_exit_code=0`、`backend_removed=true`；同脚本 `crash_repro` 在开关打开时复现第二窗口（是否崩溃按运行记录，属竞态）。
- 结论（2026-12-01 用户决定）：B8-09 **转为延期交付项**，不再投入多引擎排查；实现、通道、开关与本文故障记录全部保留，默认禁用，不计入 r11 本次验收门槛。恢复方式：引擎侧修复或改「单引擎多 View」后设 `AW_SESSION_WINDOWS=1` 复验。

## ISSUE-023 独立复核发现 10 处文档统计/证据登记与事实不符（已修复）

- 发现方式：S7e 独立验收复核逐行解析清单与证据表，对照代码、产物与 git 仓库。
- 现象：
  1. `01-FEATURE-INVENTORY.md` 汇总写「70 项：69 通过 / 1 DEFERRED / 1 N/A」，69+1+1=71 自相矛盾，且全表并不存在 N/A 条目；
  2. 同文件写「前端功能 68 项」，实际 B 段 70 项；
  3. `MIGRATION-STATE.md` 两处陈旧统计（68 ✅ / 1 WIP / 1 N/A；33 MIGRATED / 23 PARTIAL / 13 MISSING / 1 N_A）与修订后的口径冲突；
  4. `MIGRATION-STATE.md` 写旧 `ui/` 28 个文件，实测 27 个 .py；
  5. `07-TEST-ACCEPTANCE.md` 登记 `scripts/acceptance_lifecycle.py`，该文件从未存在；
  6. 同文件写 `app.so` 7,635,928 B，实物 7,685,080 B；
  7. 第二引擎崩溃登记为 ISSUE-021（实际是闪屏括号编译错误），真实编号为 ISSUE-022，涉及 `session_window.dart`、`flutter_window.cpp`、`s7d` 产物；
  8. 07 写「记录 0xC0000005 复现」，而 `window_result.json` 当次为 `reproduced=false`，复现证据在本文 ISSUE-022；
  9. `s7e/regression.json` 未入库且绑定在旧 HEAD。
- 修复：全部按事实改写；`analyze.log` 在 HEAD 重新生成（原日志是修复前的旧文件，属证据卫生问题）；`regression.json` 绑定 `c81dc5b` 入库；ISSUE 编号在代码注释与产物中同步更正。
- 结论：不涉及产品缺陷，属文档夸大与证据陈旧。复核方要求「移除前必须修正」，已完成。

