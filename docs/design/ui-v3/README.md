# AgentWorkbench UI/UX V3 · Typography & Density

这是 **V3 设计规范**，不是生产 UI 代码。目标是把全局字体、控件尺寸、三档密度和字体缩放固定成可执行的 Design Tokens，后续 V3 原型和 Qt 组件库都从这里取数。

## 核心决定

- 正文、聊天、输入框：**16px**；聊天行高 **28px**，普通正文 **26px**。
- 导航 **15px**，会话列表 **16px**，辅助信息 **14px**。
- 会话标题 **20px**，页面标题 **24px**，品牌标题 **28px**。
- 字体：**Source Han Sans SC + Inter + Cascadia Code**。
- 密度：**紧凑 / 标准 / 舒适**，默认标准；密度不改字号，只改控件高度、间距和留白。
- 字体缩放：**90%–130%**，独立于密度；控件用 `min-height` 自然增高。
- 全部尺寸从 `tokens/design-tokens.json` 生成，页面禁止硬编码字号。

## 打开预览

开发预览（依赖 `tokens/tokens.css`）：

```text
docs/design/ui-v3/typography-density.html
```

分享或单独发送时，打开已内联 Tokens 的单文件版本：

```text
docs/design/ui-v3/typography-density-standalone.html
```

预览页支持密度切换、字体缩放和深浅主题切换。当前预览机未单独安装 Source Han Sans SC，浏览器会回退到 Noto Sans SC；正式包随附思源后以思源为准。

## 截图

- `screenshots/v3-type-top.png` — 桌面浅色：字体阶梯与顶部控制条。
- `screenshots/v3-workspace.png` — 标准密度：真实会话工作台。
- `screenshots/v3-density.png` — 紧凑 / 标准 / 舒适三档对比。
- `screenshots/v3-workspace-scale130.png` — 标准密度 + 130% 字体缩放。
- `screenshots/v3-workspace-dark.png` — 深色工作台。
- `screenshots/v3-mobile-top.png` — 390px 移动端顶部。
- `screenshots/v3-mobile-table.png` — 移动端表格内部横向滚动。

## 文件

- `TYPOGRAPHY-AND-DENSITY.md` — 完整规范、组件尺寸、Qt 落地与验收清单。
- `typography-density.html` — 可交互的字体/密度开发预览。
- `typography-density-standalone.html` — 内联 `tokens.css` 的单文件预览，适合分享。
- `tokens/design-tokens.json` — 唯一事实来源。
- `tokens/build_tokens.py` — 从 JSON 生成 CSS。
- `tokens/build_preview.py` — 把 `tokens.css` 内联进单文件预览。
- `tokens/tokens.css` — 生成的全局变量，页面只引用变量。
- `screenshots/` — 预览截图。

## 重新生成

```powershell
cd G:\AgentWorkbench
.\.venv\Scripts\python.exe docs\design\ui-v3\tokens\build_tokens.py
.\.venv\Scripts\python.exe docs\design\ui-v3\tokens\build_preview.py
```

修改字号、控件高度、间距或密度时，先改 `design-tokens.json`，再重新生成 `tokens.css` 和单文件预览。不要直接编辑生成文件。

## 边界

- 本轮没有修改 `src/agent_workbench/ui`。
- 没有修改 Runtime、数据库、Adapter 或业务逻辑。
- 颜色、阴影、圆角和动效不在本规范内；这里只锁定字体、尺寸、密度和缩放。
- 预览页自身的画布宽度与展示容器常量不进入生产 Tokens；产品组件尺寸必须从 `component.*` 取。
- 预览里的交互是设计演示，不代表已实现。
- R6 的五项已知边界仍然存在，不因本规范消失。
