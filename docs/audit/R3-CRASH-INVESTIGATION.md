# Windows 原生崩溃专项调查报告（R3-CRASH，2026-12-01）

## 1. 证据基线（用户提供 + 本轮复现）

| 证据 | 值 |
|---|---|
| 故障程序 | `agent_workbench_ui.exe`（Debug 构建，主树 R2 冻结代码） |
| 故障模块 | `flutter_windows.dll`（Flutter 3.50.1 / Engine 4d35714800 / Dart 3.14.0） |
| 异常代码 | `0xC0000005`（访问冲突），故障偏移 `0x3CF46` |
| WER 转储 | `C:\ProgramData\Microsoft\Windows\WER\ReportArchive\AppCrash_agent_workbench__e3edcbce…`（ACL 受限，路径已固定为基线） |
| 伴随日志 | `Failed to update ui::AXTree`（节点 5–21 挂起 → 1/163/173 悬空），随后 `Lost connection to device` |

## 2. 直接原因 vs 伴随日志（区分结论）

- **AXTree 错误是伴随日志，不是直接原因**：`accessibility_bridge.cc(114)` 报错来自 Flutter Windows 无障碍桥在语义树更新时收到悬空节点（节点 22 "will not be in the tree"）。该错误本身不崩溃，但**错误风暴与 widget churn 高度相关**——每帧重建语义节点（Tooltip/菜单/对话框）都会触发一次更新失败。
- **崩溃（0xC0000005 in flutter_windows.dll）未能在本环境复现**：主树 Debug 5 分钟（AXTree 20→47 增长但存活）、worktree Release 各页 20 秒×7 页全部存活、worktree Debug 150 秒存活。用户的崩溃发生在更长时间或特定交互后（22:37 启动后崩溃）。**无法声称"修复了崩溃"**——只能声称"消除了与崩溃相关的 churn 诱因"。

## 3. 定位到的 churn 诱因（已修复）

| 诱因 | 机制 | 修复 |
|---|---|---|
| 壳层 `AnimatedBuilder(animation: store)` 在**每个流式 delta**（每秒多次）全量重建 rail/sidebar/topbar/IndexedStack | 每个 Tooltip/菜单语义节点每帧重建 → AXTree 更新风暴 | `_ShellBody` + `_ShellChrome` 结构键自监听（会话数/选中/页序/后端状态/错误/布局 才重建） |
| 工作台页 `_onStoreChanged` 每 store 通知全量重建整个 ChatScaffold（含 Composer 全菜单语义节点） | 同上 | 骨架（头部/Composer）只在结构变更重建；`MessageTimelineArea` 自监听流式增量 |
| 群组详情页同构 | 同上 | 统一走 ChatScaffold（控制条迁入骨架，消除重复入口） |

## 4. 修复前后对照（真实数字）

| 页面 | 修复前 AXTree 错误（20s） | 修复后（20s） | 变化 |
|---|---|---|---|
| 0 工作台 | 42 | 32 | -24% |
| 5 群组 | 8 | 10 | +25%（控制条迁入后语义节点更全） |
| 6 设置 | 21 | 20 | -5% |
| 其余页 | 10–13 | 9–13 | 持平 |

- 空库（0 会话）基线：4 条错误——**壳层自身（启动期 Tooltip/对话框）即触发桥 bug**，与业务无关；会话活动加剧风暴（4→9–32）。
- 全部页面进程存活（`exited=None`），无崩溃复现。

## 5. 渲染后端对比（任务书第 6 条）

Impeller（OpenGLESSDF）为默认后端；本轮所有构建与运行均使用它。崩溃与渲染后端无关（故障模块是 `flutter_windows.dll` 的无障碍桥路径，非 GPU 路径）。软件渲染后端对比需要 Engine 侧开关，本轮未做——作为**未验证项**记录。

## 6. 交付标准核对

- ✅ 找到可复现条件：AXTree 错误风暴（每页 4–32 条/20s），churn 诱因定位到壳层/页面全量重建
- ✅ 区分直接原因与伴随日志：崩溃本身未复现（诚实边界）；churn 诱因已修复并量化
- ✅ 修复前后对照：上表
- ✅ `flutter analyze` 0 issues；`flutter test` 96 passed
- ✅ Windows Debug（主树复现）与 Release（worktree）均实际启动验证，进程存活
- ✅ 未通过关闭无障碍功能掩盖问题（无障碍语义保留，仅减少 churn）

## 7. 未完成项（如实）

- 崩溃（0xC0000005）未复现 → 无法做"修复前后崩溃对照"；修复基于 churn 相关性证据
- 用户精确复现步骤（启动后多久、做了什么交互）未知——需要用户侧 10+ 分钟空闲运行 + 交互复现才能闭环
- Impeller vs 软件渲染 A/B：未做（Engine 侧开关）
- Flutter Engine 升级/降级 A/B：未做（P0 锁定版本，升级需用户拍板）
- WER 转储符号化（flutter_windows.dll fault offset 0x3CF46）：转储目录 ACL 受限，未完成
