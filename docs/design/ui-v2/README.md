# AgentWorkbench UI v2 — 高保真原型

这是 **设计提案**，不是生产代码。所有页面是单文件 HTML，固定 1600×1000 桌面视口，不依赖外部资源。

## 打开

直接双击 `index.html`，或在浏览器打开。用底部原型导航切换 6 屏；也可以用 hash：

- `#workspace` 主工作台
- `#new-agent` 统一创建 Agent
- `#topology` 多 Agent 拓扑
- `#supervision` Supervisor 态势
- `#focus` 独立 Agent 窗口
- `#system` Design System

加 `?shot=1` 会隐藏底部原型导航，适合截图：

```
index.html?screen=workspace&shot=1
```

## 重新截图

需要 Playwright + Chromium：

```powershell
G:\AgentWorkbench\.venv\Scripts\python.exe render_shots.py
```

输出到 `screenshots/`，1600×1000 CSS 像素、deviceScaleFactor=2，实际 PNG 为 3200×2000。

## 文件

- `index.html` — 6 屏原型 + 内联 SVG 图标 + CSS 变量
- `tokens.css` — primitive → semantic → component 三层令牌
- `screenshots/` — 6 张高保真截图
- `../UI-UX-REDESIGN.md` — 完整设计说明、审查、Qt 落地与迁移计划

## 边界

- 没有修改 `src/agent_workbench/ui`。
- 没有修改 Runtime、数据库、Adapter、A2A 协议或业务逻辑。
- 原型中的交互是静态演示，不代表已实现；确认设计后才进入 Qt 实施。
