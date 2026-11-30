# AgentWorkbench V2 · 实际运行截图

这些截图来自 **PySide6 真实窗口** 的 `QWidget.grab()`，不是 HTML 原型或手工绘制的效果图。数据来自独立演示库 `G:\AgentWorkbench\.p0tmp\uiv2demo-home`，不会写入日常使用的数据库。

| 文件 | 视图 |
| --- | --- |
| `workspace-dark.png` | 工作台，深色主题，含流式消息、内联工具卡与 Composer |
| `workspace-light.png` | 同一工作台，浅色主题 |
| `new-agent.png` | 统一创建 Agent 弹窗，Web 路线 + 权限开关 |
| `topology.png` | 可编辑拓扑，选中 Docs Index Agent 后的 Node Inspector |
| `tasks.png` | Tasks 页，任务表与右侧详情 |
| `supervision.png` | Supervision 态势页，KPI、告警流、规则与 7 日信号 |
| `memory.png` | Memory 页，项目作用域与 MEMORY.md 编辑器 |
| `settings.png` | Settings 页，主题、语言、连接与 Runtime |
| `focus-dark.png` | 独立 Agent 窗口，左侧身份/权限、中间对话、右侧 Inspector |

## 复现

```powershell
cd G:\AgentWorkbench
$env:AGENT_WORKBENCH_DATA_DIR="G:\AgentWorkbench\.p0tmp\uiv2demo-home"
.\.venv\Scripts\python.exe docs\design\ui-v2\render_app_shots.py
```

## 边界

- 不修改 Runtime、数据库、Adapter、A2A 协议或业务逻辑；界面只消费 `AppService`。
- 主题支持 `system / dark / light`，默认 `system`；会话中切换会重建工作台 Shell，不重启 Runtime。浅色主题的信号色使用 `#5C8A00`，避免 `#C8F26B` 在白底上对比度不足。
- 三栏（Agent 列表 / 内容 / Run Inspector）均可拖拽、折叠并持久化；Run Inspector 默认折叠。页面切换不会把“临时隐藏侧栏”误写成“用户折叠偏好”。
- 拓扑第一版支持节点拖拽、框选、滚轮缩放、中键平移、自动布局、新建连线、编辑关系和实时运行状态。删除一条边会调用 `stop_collaboration` 结束整条协作关系，而不是只删一行 `collab_edges`；双向协作会双向停止。
- A2A 卡在 UI 中保留为“保留路线 · 暂不可创建”，因为现有 `adapters/registry.py` 与 `AppService.create_session` 仍明确拒绝 A2A；未用假路由冒充可用。
- 截图为 1600×1000（独立窗口 1180×820），另在 1120×720 下做过布局收缩检查。
- 最新版真实启动命令：`G:\AgentWorkbench\start-gui.cmd` 或 `.venv\Scripts\pythonw.exe -m agent_workbench`。
