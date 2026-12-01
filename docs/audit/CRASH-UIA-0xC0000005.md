# 0xC0000005 闪退根因报告（前端必现崩溃）

- 日期：2026-12-02
- 现象：AgentWorkbench Flutter 桌面端，操作前端界面（点击、弹窗、拖拽窗口大小）必现闪退，无 Dart 报错。
- 结论：**Flutter 3.50.1 Windows 引擎（flutter_windows.dll）无障碍桥 UIA 实现中的空指针缺陷**，由本应用语义树的节点 reparent 触发；不是业务 Dart 代码的异常，也无法用 Dart 侧 try/catch 拦住。

## 1. 崩溃现场（符号化后的确定栈）

崩溃转储 `%LOCALAPPDATA%\CrashDumps\agent_workbench_ui.exe.19344.dmp`（另有 6 份同类转储）：

- 异常码 `EXCEPTION_ACCESS_VIOLATION (0xC0000005)`
- `ExceptionInformation = [0, 0x48]` → 读地址 `0x48`，典型 `this == nullptr` 后再取 `+0x48` 成员
- 事件日志：`Application` / Id 1000 / 故障模块 `flutter_windows.dll` / 偏移 `0x3cf46`

用引擎自带的 PDB（`.tools\flutter\bin\cache\artifacts\engine\windows-x64\flutter_windows.dll.pdb`，264 MB，dbghelp 符号化）解析出的栈：

```
flutter::AccessibilityBridge::CreateRemoveReparentedNodesUpdate + 0xBA   ← 崩溃点
flutter::AccessibilityBridge::CommitUpdates + 0x40
std::_Hash<... AccessibiliyBridge::SemanticsNode ...>::_Try_emplace + 0x21C
flutter::AccessibilityBridge::AddFlutterSemanticsNodeUpdate + 0x152
```

含义：引擎在把「被重新挂父节点（reparented）」的语义节点写回 UIA 更新列表时，从一个 map 里取节点失败（拿到空指针），随后解引用 `+0x48` 崩溃。这是引擎内部数据一致性问题，Dart 层完全感知不到，所以 `crash.ui.log` 里只有渲染警告、没有异常栈。

引擎版本：`Flutter 3.50.1 stable`，引擎哈希 `51379e6df48ea8ee7205623b90fe66491cad8df3`（revision `4d35714800`，2026-11-18），**已是当前 stable 最新**，没有「升级到修复版」这条路。

## 2. 触发条件实验（A/B 对照）

| 实验 | 条件 | 结果 |
|---|---|---|
| A | UIA 客户端（`AutomationElement.FromHandle`）附着后 `SetWindowPos` 改变窗口尺寸 6 次 | 崩溃，退出码 `0xC000041D` |
| B | 不附着任何 UIA 客户端，只做同样的尺寸变化 | **同样崩溃** → UIA 客户端不是必要条件 |
| C | `AW_DISABLE_UIA=1`，顶层窗口拦截 `WM_GETOBJECT` 返回 0，再做尺寸变化 ×8 | 首轮存活 8 次；后续复测在第 1 次就崩（不稳定，见 §3） |
| D | 追加 `SetWindowSubclass` 拦截 Flutter 子视图窗口的 `WM_GETOBJECT` | 仍崩溃；UIA 枚举 `descendants=1`，说明确实没有 provider 了 |
| E | 真实鼠标点击（SendInput）消息区 / 顶栏「新建会话」 | 存活，截图正常 |
| F | **对照组**：`flutter create` 生成的原生 Flutter 应用，同样 8 次尺寸变化 | **完全不崩** |

关键推论：

1. 崩溃与「无障碍语义树重建」强相关，与 Impeller、软件渲染、数据库内容无关。
2. 同机同引擎的原生 Flutter 应用不崩 → 引擎本身在这些环境里可用，**是 AgentWorkbench 的语义树形态踩中了引擎缺陷**（节点 reparent）。
3. 所以「100% 闪退」的真实含义是：只要语义树发生一次 reparent（弹窗进场动画、页面切换、列表重排、窗口尺寸变化都会触发），就必崩。

## 3. 为什么现有的 `AW_DISABLE_UIA` 拦截无效（已实测证伪）

在 `frontend\lib\main.dart` 临时加了语义探针（`SemanticsBinding.instance.semanticsEnabled` 每 2 秒打印一次），在 `AW_DISABLE_UIA=1` 下运行：

```
SEM_PROBE semanticsEnabled=true
```

即使顶层窗口和 Flutter 子视图窗口的 `WM_GETOBJECT` 全部拦截（UIA 侧确认 `descendants=1`、无 provider），**Dart 侧语义仍然是开启状态**，随后「打开对话框 + 改变窗口尺寸」依旧崩溃（退出码 `-1073740771` = `0xC000041D`）。

原因：本机有常驻 UIA 客户端（屏幕阅读/自动化类程序，例如正在运行的助手本体），引擎在启动阶段就判定「有 UIA 客户端在监听」并建立无障碍桥，此后拦截 `WM_GETOBJECT` 只是不再对外暴露 provider，桥本身和语义树更新仍在跑。

结论：**该 native 变通方案不能作为交付修复**，只能作为诊断开关保留。

## 4. 可选处置路线

### 路线一：换用引擎的 legacy IAccessible 模式（不牺牲无障碍，改动中等）

引擎头文件 `flutter_windows.h` 暴露了：

```c
typedef enum {
  DefaultAccessibilityMode,
  IAccessibleMode,
  IAccessibleExMode,
} FlutterDesktopAccessibilityMode;

struct FlutterDesktopEngineProperties {
  ...
  FlutterDesktopAccessibilityMode accessibility_mode;
};
```

`DefaultAccessibilityMode` 在 Win10+ 走 UIA（即崩溃实现），`IAccessibleMode` 走老的 MSAA 通道。要把模式注入进去，必须绕开 `cpp_client_wrapper` 的 `FlutterViewController(width, height, DartProject)`（它内部固定用默认模式），改为用 C API 自行 `FlutterDesktopEngineCreate()` + `FlutterDesktopViewControllerCreate()`，再把这个 view 的 HWND 挂进现有 `Win32Window` 宿主。

- 代价：`flutter_window.cpp` 的窗口宿主需要重写约 80–120 行；`session_window.h`（第二引擎/独立会话窗口）也要同步改造。
- 收益：保留无障碍能力，绕开出问题的 UIA 实现。
- 风险：MSAA 通道在新系统上的行为未验证；若崩溃点其实被两条通道共用，则无效（需先做 1 小时验证实验）。

### 路线二：彻底关闭 Windows 无障碍（最快见效，牺牲可访问性）

在引擎建立无障碍桥之前就让它「看不到 UIA 客户端」。可行做法是做进程内 `uiautomationcore` 相关导出的二次跳转（引擎用 `GetProcAddress` 取 `UiaReturnRawElementProvider` / `UiaRaiseAutomationEvent`，需在模块加载后 patch 调用点或做 detour），让引擎的探测始终返回「无客户端」。

- 代价：native 代码 50–100 行 + 一个 detour 依赖；需要在 `WinMain` 里引擎创建前完成。
- 收益：一次性解决所有 reparent 崩溃，验证成本低。
- 代价（产品层面）：Windows 屏幕阅读器（讲述人、NVDA）读不到本应用。需要产品明确接受。

### 路线三：等/推上游修复（不改本地代码）

引擎已是最新 stable（3.50.1，11-18 发布）。可以拿本报告的符号化栈去 flutter/flutter 提 issue，附最小复现（我们的应用不便公开，可用对照组复现不出，需要构造 reparent 场景）。

- 代价：周期不可控，期间前端仍然必崩。

### 路线四：应用侧规避 reparent（不可靠，不推荐作为主方案）

理论上可以给弹窗/页面切换关掉过渡动画、给列表项稳定 `Key`、避免 `IndexedStack`/`AnimatedSwitcher`，减少 reparent 次数。但实验 C 已经证明「只改变窗口尺寸」也会崩，说明布局重排本身就产生 reparent，绕不干净，只能降低概率。

## 5. 建议

1. 先做路线一的一小时验证实验（`IAccessibleMode`）：若它能撑过「弹窗 + 连续 resize」压力测试，就直接落地，产品不用牺牲无障碍。
2. 若路线一无效，走路线二并明确记录「Windows 无障碍不可用」的产品取舍。
3. 两条都附带把本报告 + 符号化栈提交上游 issue。

## 6. 复现与验证脚本（临时，未入库）

- `G:\AgentWorkbench\.tmp-resize2.ps1 on|off`：启动 Debug 版后连续 8 次 `SetWindowPos`，检测进程是否退出。`on`（不设开关）第 1 次即崩，`off`（`AW_DISABLE_UIA=1`）首轮存活。
- `G:\AgentWorkbench\.tmp-stress.ps1 on|off`：10 次真实点击 + 10 次 resize，逐次落盘截图。
- `G:\AgentWorkbench\.tmp-sem.ps1 on|off`：带 `--sem-probe` 启动，点击「新建会话」→ 改变尺寸，并输出 `SEM_PROBE` 语义开关状态。
- `G:\AgentWorkbench\.tmp-probe.ps1 <exe> resize`：对任意 Flutter 应用做同样的 resize 压力测试（对照组用）。
- 对照组工程：`G:\AW-FLUTTERTEST`（`flutter create` 原生工程）。
- 符号化：`.tmp-symbolize.ps1`（dbghelp）+ `flutter_windows.dll.pdb`；转储解析 `.tmp-dumpwalk.py`（venv 已装 `minidump`）。

启动必须带：

```powershell
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
```
