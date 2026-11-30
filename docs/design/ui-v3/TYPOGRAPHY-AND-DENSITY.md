# AgentWorkbench V3 · 全局字体与组件尺寸规范

状态：设计规范，0.1.0。对应 Tokens：`docs/design/ui-v3/tokens/design-tokens.json`。本轮不修改 `src/agent_workbench/ui`，不改变 Runtime、数据库、Adapter 或业务逻辑。

## 1. 结论

V3 不再以传统 Win11 紧凑桌面软件的 12–14px 字号作为主基准。默认阅读基准改为：

- 聊天正文、普通正文、输入框：**16px**，行高 **26–28px**。
- 一级/二级导航：**15px**；会话列表主行：**16px**。
- 辅助信息：**14px**。
- 会话标题：**20px**。
- 页面标题：**24px**。
- 品牌标题：**28px**。
- 代码与日志：**13px**，行高 20px，等宽字体。

字体体系为 **思源黑体 SC + Inter + Cascadia Code**：

- 中文主字体：Source Han Sans SC（思源黑体 SC）。
- 拉丁字母、数字、指标：Inter，数字使用 `tabular-nums`。
- 代码、终端、工具参数、原始日志：Cascadia Code。

目标是让 AgentWorkbench 拥有独立的现代产品视觉体系，而不是复刻 Windows 系统界面。V3 不依赖 Mica/Acrylic 作为主要视觉语言；颜色系统另行定义，本规范只锁定字体、尺寸、密度与缩放。

## 2. 字体栈

| 角色 | 字体栈 | 用途 |
|---|---|---|
| 中文主字体 | `Source Han Sans SC`, `Noto Sans SC`, `Microsoft YaHei UI`, `sans-serif` | 中文正文、标题、按钮、导航 |
| 拉丁/数字 | `Inter`, `Source Han Sans SC`, `Noto Sans SC`, `Microsoft YaHei UI`, `sans-serif` | 英文、数字、指标、混合排版 |
| 等宽 | `Cascadia Code`, `JetBrains Mono`, `Consolas`, `monospace` | 代码、日志、工具参数、终端 |

实现约定：

- 使用 `QFont.setFamilies([...])` 设置回退链，不依赖单一 `family`。
- 中文不设置负字距；仅 24/28px 标题允许 `-0.01em` 紧字距。
- 思源黑体优先使用可变字体；若使用静态字重，`600` 映射到 `Bold`，`500` 映射到 `Medium`，不使用合成粗体。
- 生产构建通过 `QFontDatabase.addApplicationFont` 加载随包字体；加载失败时回退到系统字体，不阻塞启动。
- 三款字体均为 SIL OFL，可随应用分发；打包时只保留所需字重并做子集化，避免无谓体积。
- 当前 Windows 预览机未单独安装 Source Han Sans SC，浏览器按字体栈回退到 Noto Sans SC；正式包随附思源后，以思源黑体 SC 的渲染结果为准。

## 3. 字号与行高

| Token | 用途 | 字号 | 行高 | 字重 |
|---|---|---:|---:|---:|
| `type.brand` | 品牌名、欢迎页主标题 | 28px | 38px | 600 |
| `type.pageTitle` | 页面标题、独立窗口标题 | 24px | 32px | 600 |
| `type.sectionTitle` | 区块标题、面板标题 | 20px | 28px | 600 |
| `type.conversationTitle` | 会话标题、协作空间标题 | 20px | 28px | 600 |
| `type.nav` | 一级/二级导航 | 15px | 22px | 500 |
| `type.sessionTitle` | 会话列表主行、Agent 名称 | 16px | 24px | 500 |
| `type.body` | 普通正文、说明、卡片正文 | 16px | 26px | 400 |
| `type.chat` | 聊天正文、Markdown 段落 | 16px | 28px | 400 |
| `type.input` | 聊天输入框、表单输入、搜索 | 16px | 26px | 400 |
| `type.button` | 按钮、菜单项、工具栏操作 | 15px | 20px | 500 |
| `type.label` | 表单标签、字段名、表头 | 14px | 20px | 500 |
| `type.secondary` | 辅助说明、时间、来源、状态 | 14px | 22px | 400 |
| `type.caption` | 列表次要信息、卡片脚注 | 14px | 20px | 400 |
| `type.micro` | 仅计数徽标、角标 | 12px | 16px | 500 |
| `type.code` | 代码、日志、工具参数 | 13px | 20px | 400 |
| `type.metric` | 运行指标、KPI、统计数字 | 28px | 36px | 600 |
| `type.tableHeader` | 表格表头 | 14px | 20px | 500 |
| `type.tableCell` | 表格单元格 | 14px | 22px | 400 |
| `type.tool` | 工具调用卡片、事件条目 | 14px | 22px | 400 |

规则：

- 正文最小 16px；说明性文字最小 14px。12px 只能用于计数、未读数、角标，不得承载需要阅读的句子。
- 中文正文行高不低于字号的 1.6 倍；聊天正文使用 28px，保证长段落和 Markdown 列表不拥挤。
- 所有字号、行高、字重、字距必须从 `type.*` 语义 Token 取，不在页面写 `16px`、`1.6` 等字面量。
- 表格、工具卡片可以使用 14px，但不得低于 14px。

## 4. 三档显示密度

默认 **标准（standard）**。密度只改变控件高度、内边距、间距、图标容器和留白，**不改变字号**。这样紧凑模式不会把正文压回 14px，舒适模式也不会把信息稀释成低密度大屏。

| 项目 | 紧凑 compact | 标准 standard | 舒适 comfortable |
|---|---:|---:|---:|
| 按钮高度 | 30px | 36px | 42px |
| 输入框高度 | 34px | 40px | 48px |
| 列表行最小高度 | 36px | 44px | 52px |
| 图标尺寸 | 16px | 20px | 24px |
| 图标按钮 | 28px | 36px | 44px |
| 页面内边距 | 16px | 24px | 32px |
| 卡片内边距 | 12px | 16px | 20px |
| 卡片间距 | 10px | 12px | 16px |
| 基础间距 xs / sm / md / lg / xl | 4 / 6 / 10 / 16 / 24 | 4 / 8 / 12 / 20 / 32 | 6 / 10 / 16 / 24 / 40 |
| 顶栏高度 | 48px | 56px | 64px |
| 侧栏宽度 | 260px | 280px | 300px |
| 输入区最小高度 | 48px | 56px | 64px |
| 工具栏高度 | 32px | 40px | 48px |
| 表格行高 | 36px | 44px | 52px |
| 模态框内边距 | 16px | 24px | 32px |
| Toast 高度 | 36px | 40px | 44px |

密度实现规则：

- 控件使用 `min-height`，不使用固定 `height`；字体放大时控件通过 padding + line-height 自然增高，不裁剪文字。
- 列表行使用 `min-height`，标题允许单行省略，副标题允许两行；不为固定行高牺牲可读性。
- 紧凑模式是“减少留白”，不是“缩小字号”；标准模式是默认；舒适模式主要面向触控、演示和长时间阅读。
- 密度切换即时生效，不重启；同一窗口内所有组件同步切换。
- 密度不改变颜色、圆角和图标语义，只改变尺寸与间距。

## 5. 组件尺寸

| 组件 | 规格 |
|---|---|
| Button | 高度 30/36/42；左右内边距 12/16/20；上下 4/6/8；图标与文字间距 6/8/10；圆角 8；最小宽度 64 |
| Input | 高度 34/40/48；左右内边距 12/16/20；上下 6/6/10；圆角 8；聚焦环 2px + 2px offset |
| List row | 最小高度 36/44/52；左右内边距 10/12/16；行间距 2/4/6；圆角 8 |
| Icon | 16/20/24；SVG；线性图标 stroke 1.75；图标按钮 28/36/44 |
| Sidebar | 260/280/300；最小 240；最大 320；可拖拽 |
| Top bar | 48/56/64；左右内边距与页面一致 |
| Composer | 最小 48/56/64；最大 168；内边距 10/12/16；圆角 12 |
| Chat bubble | 最大宽度 720；左右 12/16/16；上下 8/10/12；圆角 12 |
| Table | 行高 36/44/52；单元格左右 10/12/16；上下 6/8/12；表头 14/20/500 |
| Modal | 最大宽度 720；内边距 16/24/32；圆角 16 |
| Toast | 高度 36/40/44；左右 10/12/16；圆角 8 |
| Focus | 2px 环，2px offset，6px 圆角 |

通用规则：

- 所有按钮至少 64px 宽；纯图标按钮使用正方形图标按钮尺寸。
- 主要操作、次要操作、危险操作的尺寸相同，只通过颜色和层级区分。
- 输入框、按钮、列表行的高度差保持在 4–8px 的节奏内，不要出现 30/41/47 这种无规律数值。
- 组件间距使用 `gap.*` 语义 Token，不直接写 `margin: 13px`。
- 图标与文字基线对齐；不要用固定 `line-height` 让图标“看起来居中”。

## 6. 独立字体缩放

字体缩放是独立于密度的用户设置：

- 范围：90%–130%，步进 5%，默认 100%。
- 只缩放字号与行高；控件通过 `min-height` 自然增高。
- 不缩放图标、边框、圆角、侧栏宽度；这些由密度决定。
- 缩放后必须重新计算文本宽度、省略号和换行；不允许裁切、重叠、横向溢出。
- 130% 时正文 20.8px、聊天行高 36.4px；输入框高度约 47.8px，明显高于标准密度的 40px，而不是固定不变。
- 字体缩放与密度可以组合：例如“紧凑 + 110%”“舒适 + 90%”。
- 设置持久化到用户配置；切换后立即生效，不需要重启应用。

推荐实现：

```python
size = round(base_size * font_scale)
line = round(base_line * font_scale)
control_min_height = max(density_height, line + 2 * padding_y)
```

不要用 `QFont.setPointSize` 做跨 DPI 缩放；统一使用逻辑像素和 `setPixelSize`，由 Qt 处理设备缩放。

## 7. Windows 高 DPI

- Qt6 默认启用高 DPI 缩放；在创建 `QApplication` 之前设置 `QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)`。
- 设置 `Qt.ApplicationAttribute.AA_UseHighDpiPixmaps`；不要手动把 Token 乘以 1.25/1.5。
- Token 中的 px 是 Qt 逻辑像素；在 125%/150%/200% 缩放下由 Qt 映射到设备像素。
- 图标优先 SVG；必须使用位图时提供 1x/2x，设置 `QPixmap.setDevicePixelRatio`。
- 边框使用逻辑 1px；不要用固定设备像素画细线。
- 字体使用 `QFont.setPixelSize`；行高由 `QFontMetrics` 或 Token 行高控制，不用 `setPointSize` 混用。
- 验收矩阵：100%、125%、150%、175%、200%；单屏与多屏不同 DPI；中英文混排；长中文段落；代码块横向滚动。
- 中文渲染保持系统 ClearType/抗锯齿，不关闭字体平滑；不使用合成粗体。

## 8. Design Tokens

唯一事实来源：

```text
docs/design/ui-v3/tokens/design-tokens.json
```

生成物：

```text
docs/design/ui-v3/tokens/tokens.css
```

生成命令：

```powershell
G:\AgentWorkbench\.venv\Scripts\python.exe docs\design\ui-v3\tokens\build_tokens.py
G:\AgentWorkbench\.venv\Scripts\python.exe docs\design\ui-v3\tokens\build_preview.py
```

`build_preview.py` 会把 `tokens.css` 内联到 `typography-density-standalone.html`；单文件预览不依赖相对路径，便于单独发送。

Token 分层：

1. **Primitive**：字体家族、字号、行高、字重、间距、圆角、边框。
2. **Semantic**：`type.body`、`type.chat`、`type.nav`、`type.sessionTitle`、`type.secondary` 等阅读角色。
3. **Density**：`density.standard.button.height` 等三档尺寸。
4. **Component**：`component.button.height`、`component.input.height`、`component.list.rowHeight` 等组件别名。
5. **Layout**：窗口最小尺寸、内容最大宽度、侧栏宽度、检查器宽度。

硬性规则：

- 产品页面和组件不得出现 `font-size: 16px`、`padding: 13px`、`height: 41px` 等字面量；预览文档自身的画布宽度（如 hero copy 720px、表格最小宽度 640px）只属于展示容器，不得复用到产品组件。
- QSS 不支持 CSS 变量；生产实现必须由 `ThemeManager` 从 JSON 解析后生成 QSS，或按密度/缩放组合缓存生成结果。
- HTML 原型必须使用 `var(--type-*)`、`var(--density-*)`、`var(--button-height)` 等变量。
- 新增字号或控件尺寸先改 JSON，再生成 CSS/QSS；禁止在页面里临时加一个“差不多”的数值。
- 代码审查增加 grep 检查：`font-size:\s*\d` 只允许出现在生成文件或 Tokens 定义中。

Qt 实现注意：

- QSS **不支持** `line-height`。聊天正文、Markdown、说明文字用 `QTextDocument` + `QTextBlockFormat.setLineHeight(160, QTextBlockFormat.ProportionalHeight)`（聊天用 175）；列表行由 `QStyledItemDelegate.sizeHint()` 结合 `QFontMetrics` 和密度 padding 计算。
- Qt 的 `QFont.setPixelSize()` 只接受整数；缩放后的字号和行高按 `round()` 取整，再用于 QSS/QFont。不要保留 20.8px 这样的浮点值给 Qt。
- 按钮、输入框、列表行在 QSS 中使用 `min-height`，不要写死 `height`；字体放大时由内容撑开。
- QSS 的 `font-size` 与 `QFont.setPixelSize()` 只能有一个最终来源；建议统一由 `ThemeManager` 生成 QSS，业务控件不单独改字体。
- 变量字体在 Qt6 的支持取决于版本；若目标 Qt 版本对可变字体支持不稳定，打包时改为静态字重（Regular / Medium / Bold），不要依赖合成粗体。

### Qt 落地建议

```python
# 伪代码：生产实现从 JSON 解析，不在这里硬编码尺寸
tokens = theme.tokens(density="standard", font_scale=1.0)

font = QFont()
font.setFamilies(["Inter", "Source Han Sans SC", "Noto Sans SC", "Microsoft YaHei UI"])
font.setPixelSize(tokens.type.body.size)
font.setWeight(QFont.Weight.Normal)

qss = theme.render_qss(tokens)  # 模板占位符来自 tokens
app.setStyleSheet(qss)
```

- `ThemeManager` 负责解析、校验、缓存和生成 QSS。
- 控件只引用语义 Token，例如 `theme.metric("button.height")`，不直接读 JSON 路径。
- 密度或字体缩放变化时，只重新生成 QSS 和字体，不重建窗口。
- 需要文本测量的地方使用 `QFontMetrics.elidedText` / `boundingRect`，不要用字符数估算。

## 9. 与 V2 的差异

| 项目 | V2 基线 | V3 |
|---|---|---|
| 正文字号 | 12–14px 为主 | 16px 为主 |
| 聊天行高 | 偏紧凑 | 28px |
| 导航/会话列表 | 12–14px | 15–16px |
| 辅助信息 | 12px 常见 | 14px |
| 会话标题 | 16–18px | 20px |
| 页面标题 | 20px | 24px |
| 品牌标题 | 24px | 28px |
| 密度 | 单一密度 | 紧凑/标准/舒适，默认标准 |
| 字体缩放 | 无独立设置 | 90%–130%，独立于密度 |
| 字体 | 系统字体为主 | 思源黑体 SC + Inter + Cascadia Code |
| 尺寸管理 | 局部 QSS | 全局 Design Tokens + 生成 |

## 10. 验收清单

- [ ] 字体缩放 100%、标准密度下，正文 16px / 26px，聊天 16px / 28px，输入 16px / 26px。
- [ ] 导航 15px，会话列表主行 16px，辅助信息 14px，会话标题 20px，页面标题 24px，品牌 28px。
- [ ] 三档密度只改变控件高度、间距和图标容器，不改变字号。
- [ ] 字体缩放 90%–130% 无裁切、无重叠、无横向溢出；输入框和按钮随行高增高。
- [ ] 100%/125%/150%/200% Windows 缩放下中英文清晰，标点不挤压，代码块可横向滚动。
- [ ] 页面 QSS/HTML 中没有硬编码字号；生成文件除外。
- [ ] 列表行、按钮、输入框使用 `min-height`，没有固定高度裁切。
- [ ] 图标为 SVG 或 1x/2x 位图；没有模糊拉伸。
- [ ] 深浅主题下字号、行高、密度一致，只切换颜色。
- [ ] 现有 109 项测试不被界面重构破坏；本轮不修改生产 UI。

## 11. 预览与文件

- 规范与预览：`docs/design/ui-v3/typography-density.html`
- 单文件预览：`docs/design/ui-v3/typography-density-standalone.html`（内联 `tokens.css`，适合分享）
- Tokens 源：`docs/design/ui-v3/tokens/design-tokens.json`
- 生成 CSS：`docs/design/ui-v3/tokens/tokens.css`
- 生成脚本：`docs/design/ui-v3/tokens/build_tokens.py`、`tokens/build_preview.py`
- 截图：`docs/design/ui-v3/screenshots/`

预览页支持：

- 密度切换：紧凑 / 标准 / 舒适。
- 字体缩放：90%–130%。
- 深浅主题切换。
- 字体阶梯、真实工作台、三档密度、组件尺寸、字体栈和落地规则。

### 本轮预览验证

用 Playwright + Chromium 对预览页做过一轮矩阵检查：

- 视口 1600 / 1024 / 390px × 三档密度 × 90% / 100% / 130%：页面横向溢出为 0。
- 标准密度 100%：正文 16 / 26px，聊天 16 / 28px，按钮 36px，输入框 40px，列表行 44px。
- 紧凑密度：按钮 30px，输入框 34px，列表行 36px；舒适密度：42 / 48 / 52px。
- 标准密度 130%：正文 20.8 / 33.8px，聊天 20.8 / 36.4px，按钮 40px，输入框约 47.8px；无裁切、无重叠。
- 390px 视口下，宽表格进入 `.table-scroll` 内部横向滚动，页面本身不横向滚动。
- 控制台无 JavaScript 报错。

这只是规范预览的浏览器验收，不等于 Qt 生产环境的 DPI、字体加载和控件验收；下方验收清单仍需在 V3 组件库落地时逐项确认。

## 12. 未决与边界

- 思源黑体 SC 采用可变字体还是静态字重，需要在打包阶段按体积和渲染一致性决定。
- 颜色系统、圆角体系、阴影和动效不在本规范内，后续单独定义。
- 12px 仅限角标；如果实际界面出现 12px 说明文字，按缺陷处理。
- 本规范不修改生产 UI；V3 方案选定并确认后，才进入 Qt 组件库实施。
- 五项 R6 已知边界不因本规范消失；UI 复杂交互、外部 Adapter 断线、`wake_ledger` 长跑、每协作拓扑图层、Migration 9 仍需后续验收。
