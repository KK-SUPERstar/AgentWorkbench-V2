# Chat UI V3 · 整改监督与验收体系（SUPERVISION）

> 版本：v3.0.0-draft 配套监督基线。本文件只规定**监督机制、可执行验收清单、IME 测试矩阵、阶段 gate**，不含任何结论性判定。
> 规范事实来源：`spec/DESIGN-SPEC.md`（§1 token 体系、§2 字号、§3 布局尺寸、§4 配色、§5 组件规则、§6 密度、§7 硬禁止项、§8 待确认项）、`spec/tokens.json`、`spec/tokens.css`。清单内数值口径一律以上述三份文件为准，本文件不另立标准。
> 本轮约束：不改 `.py` 源码、不改数据库 / Runtime / Adapter、不改 `AGENTS.md`、不提交 Git。
> 状态约定：本文所有条目判定状态一律为 `待复核`；出现"已通过 / 完成良好 / 基本满足"等自我打分式表述均视为无效记录。

---

## 1. 角色与隔离规则

### 1.1 角色定义

| 角色 | 代号 | 职责 | 禁止事项 |
|---|---|---|---|
| 执行者 | E（Executor） | 按 spec 实现整改、产出证据文件、在台账登记证据清单与复现命令；不得填写复核裁决 | 不得在证据中写自评结论；不得兼任本轮 R；不得删除 / 改写既有证据 |
| 独立复核者 | R（Reviewer） | 仅依据证据文件、源码快照与清单，逐条**重跑判定方法**并记录实测值；给出条目裁决与退回理由 | 不得接收 E 的自评结论文本；不得修改源码；不得凭印象或阅读结论判定；同一轮内不得由 E 担任 |
| 用户终审 | U（User） | 基于 R 的裁决记录与证据包做最终确认；未实现能力的口径以 U 确认为准 | — |

### 1.2 隔离规则（结构上禁止"执行者自评通过"）

1. **信息流隔离**：R 接收的材料仅限——spec 三份基线文件、待核源码及其哈希、证据文件目录、本清单；E 的自评说明、主观感受、"已完成"叙述不得进入 R 的复核材料包。交接只经文件，不经对话结论传递。
2. **同一轮角色互斥**：同一 round（同一 session、同一阶段）内，E 与 R 必须是不同执行实例 / 不同会话；E 产出的证据不得由其本人在同一轮裁决为准出。
3. **R 必须重跑判定，不阅读结论**：清单每条均给出可执行判定方法；R 必须按方法重新执行（量测命令、采样点、脚本、源码检索），把实测值写入台账；R 不得引用 E 记录的实测值作为自己的判定依据。
4. **证据与裁决分离存放**：证据（截图 / 录屏 / 命令输出 / 源码行号）由 E 产出并登记路径与哈希；裁决（准出 / 退回 / 待复核）由 R 填入台账对应列；两列不得由同一角色填写。
5. **R 无写源码权**：R 复核中发现的问题只登记为退回条目，不直接改代码；修复由 E 在后续 round 完成。
6. **不可规避项**：R 复核时若发现证据属于 §5.6 列出的"不可接受规避证据"，该条目直接判退回，不接受事后补截图解释。

### 1.3 闭环流程（退回 → 重做 → 复跑 → 差异记录）

```text
E 提交证据包（含复现命令、产物路径、文件哈希）
        │
        ▼
R 按清单逐条重跑判定方法 → 台账登记实测值
        │
   ┌────┴─────┐
   ▼          ▼
准出          退回（条目 ID + 失败实测值 + 证据定位）
   │          │
   │          ▼
   │      E 重做：只修退回条目及直接受影响项；附差异说明
   │          │
   │          ▼
   │      R 复跑：退回条目 + 受影响回归条目；记录前后差异
   │          │
   └────┬─────┘
        ▼
   汇总交 U 终审（G4）
```

- **退回记录**必须写入 `supervision/ROUND-LEDGER.md` 的"退回记录区"，包含：退回轮次、条目 ID、失败实测值、期望口径、证据定位、重做轮次、复跑结果、差异说明。
- **差异记录**只允许描述可观测差异（尺寸 / 像素 / 行号 / 命令输出变化），不写主观评价。
- 每退回一次，台账新开一行 round；历史轮次记录不得覆盖。

### 1.4 落地边界（不引入 A2A / MCP）

独立复核在现有单进程、单仓库、`main` 分支内落地：E 与 R 是**先后两个独立会话 / 独立执行实例**，通过仓库内证据目录与台账文件交接，不注册运行时子 Agent、不建通信通道、不引入新进程架构。具体纪律冲突与修订文本见 `AGENTS-CONFLICT.md`。

---

## 2. 阶段 Gate（准入 / 准出）

| Gate | 名称 | 准入条件 | 准出条件（R 复核后登记） |
|---|---|---|---|
| G0 | 设计基线冻结准入 | spec 三份文件齐备且互相一致（tokens.json ↔ tokens.css ↔ DESIGN-SPEC §2/§3/§4）；§8 待确认项逐条标注"待 U 确认"；工作树无 `.py` 改动 | 三份基线文件哈希入台账；`git diff --stat` 不含源码；EN-01 / EN-02 / EN-06 登记为待复核基线 |
| G1 | 组件实现准出 | G0 准出；证据目录按 gate 建空 | SV-01～SV-13、MS-01～MS-20、CP-01～CP-09 全部由 R 重跑判定；无退回未闭环条目 |
| G2 | IME 矩阵准出 | G1 准出；被测环境三输入法可安装切换；录屏工具可用 | IME-01～IME-08 及 §5 矩阵 P0 全格有录屏与判定记录；P1 抽测记录在案；无 §5.6 规避证据 |
| G3 | 工程纪律准出 | G1/G2 准出 | EN-01～EN-07 全部重跑；`git diff --stat` 改动面仅限 spec 三组件 + token 层；无 Mock 端到端冒充；测试基线绿 |
| G4 | 用户终审 | G1/G2/G3 准出；证据包与台账完整 | U 按证据包终审签字；未验收边界在台账"已知边界"区逐条列明，不冒充通过 |

> Gate 不得跳级：前一 gate 存在未闭环退回条目时，后一 gate 不得启动复核。

---

## 3. 验收清单

### 3.0 通用字段与量测手段

- **规范出处**：标注 DESIGN-SPEC 章节号，并附 `tokens.json` / `tokens.css` 对应键名。
- **判定方法**：只允许使用以下真实手段——
  - PowerShell 7：`Get-Content` / `Select-String` / `Get-FileHash`；
  - `G:\AgentWorkbench\.venv\Scripts\python.exe`：PySide6 offscreen 实例化读取 Qt 度量（`size()` / `maximumWidth()` / `font().pixelSize()` / `layout().spacing()` 等）、`QWidget.grab()` 导出 PNG；venv 内 playwright + chromium 仅用于 HTML 原型页；
  - .NET `System.Drawing.Bitmap`：对导出 PNG 做像素 / 区域采样；
  - `git diff --stat` / `git status`：改动面核对；
  - 禁止 PIL；禁止 `pip install` 改动 venv。
- **证据形式**：截图（`*.png`）、录屏（`*.mp4`）、源码行号（`文件路径:行号`）、命令输出（`*.txt` / `*.json`）。
- **通过标准**：数值与 spec 口径逐字 / 逐像素一致；容差仅在 spec 明确给出区间时按区间判定。
- **失败处置**：登记条目 ID、实测值、期望口径、证据定位，退回 E 重做；复跑后回归受影响条目。
- **状态**：每条默认 `待复核`。

### 3.1 SV 组：视觉 token / 字号 / 间距 / 宽度

| ID | 条目 | 规范出处 | 判定方法（可执行、可复现） | 证据形式 | 通过标准 | 失败处置 | 状态 |
|---|---|---|---|---|---|---|---|
| SV-01 | 对话正文字号 16px | §2 表"对话正文"；tokens.json `typography.body.size=16`；tokens.css `--aw-text-body:16px` | offscreen 实例化助手 / 用户消息体控件，读 `widget.font().pixelSize()`（或 QSS 解析值）；采样点：一条多段正文消息的首段、续行段；命令输出留存 | 源码行号 + 命令输出 txt + 正文区域截图 | 两处采样点正文像素字号均为 16；与全局 13px 基准（design.py L83–87）区分清楚 | 退回：记录实测字号；E 改 token 映射后 R 重跑 | 待复核 |
| SV-02 | 正文行高 28px | §2 表"对话正文"；tokens.json `typography.body.line_height=28`；tokens.css `--aw-leading-body:28px` | offscreen 测量同一条目内两行文字基线间距；或读取样式表 line-height 值；采样：≥2 行正文消息 | 命令输出 txt + 标注行高的截图 | 行高 = 28（逻辑像素，100% DPI） | 退回重跑 | 待复核 |
| SV-03 | 对话内容最大宽度 960px | §3 表"对话内容最大宽度"；tokens.json `layout.content_max_width=960`；tokens.css `--aw-content-max:960px` | offscreen 把容器拉到 ≥1280 宽，读内容列 `maximumWidth()`；截图量测左右边距内内容列宽度；窗口 <960 时另取采样点验证自适应不溢出 | 命令输出 txt + 1280 宽截图 + 窄窗口截图 | 宽屏下内容列最大宽度 = 960；窄屏按可用宽度自适应且保留两侧 padding | 退回重跑 | 待复核 |
| SV-04 | 消息垂直间距 30px（标准档） | §3 表"消息垂直间距"；§6 标准档；tokens.json `layout.message_gap.standard=30`；tokens.css `--aw-msg-gap:30px` | offscreen 连续构造 ≥3 条消息，读消息布局 `spacing()`；截图量测相邻卡片外缘垂直间隙；另测紧凑 24 / 舒适 36 两档采样 | 命令输出 txt + 三档截图 | 标准档间距 = 30；紧凑 24、舒适 36；规格区间 28–32 内不放宽标准档 | 退回重跑 | 待复核 |
| SV-05 | 用户气泡圆角 16px | §3 表"用户气泡圆角"；tokens.json `shape.bubble_user_radius=16`；tokens.css `--aw-radius-bubble:16px` | 源码检索气泡 `border-radius` 取值；截图用 .NET Bitmap 采样四角区域判定圆角半径；采样：浅色 / 深色各一条用户气泡 | 源码行号 + 双主题截图 + 采样输出 txt | 圆角 = 16；不得沿用现状 10px（components.py L510–513 现状锚点，待复核） | 退回重跑 | 待复核 |
| SV-06 | 头像 32×32 圆形 | §3 表"Agent / 用户头像"；tokens.json `sizes.agent_avatar` / `user_avatar=[32,32]`；`shape.avatar_radius=16` | offscreen 读头像控件 `size()`；截图采样判定圆形（四角透明 / 圆弧）；助手侧与用户侧各采样 | 命令输出 txt + 截图 | 宽高 = 32×32，圆形；Agent 侧品牌色描边可区分执行状态 | 退回重跑 | 待复核 |
| SV-07 | 16 个给定色值逐字一致 | §4 Light 8 色 + Dark 8 色；tokens.json `color.light` / `color.dark`；tokens.css `[data-theme]` 块 | 脚本逐键比对 tokens.json 与 tokens.css 值；再从运行实例 / QSS 渲染结果采样对应控件背景 / 文字颜色；大小写与 `#RRGGBB` 逐字比对 | 比对输出 txt/json + 双主题截图 | 下表 16 项全部逐字一致（见 §3.1 附 A）；派生色（code_bg / tool_bg / error_* 等）不在本条目逐字口径内 | 任一色值不符即退回，记录键名与实测值 | 待复核 |
| SV-08 | 无散落硬编码颜色 / 字号 | §1.2；§7.6；tokens.json `rules.no_hardcoded_styles` | `Select-String` 在三组件源码目录检索 `#RRGGBB`、`font-size:` 字面量；命中处逐条判定是否位于 token 定义层；组件 `setStyleSheet` 只允许拼接 token 变量 | 检索输出 txt + 命中行号清单 | 组件层无十六进制颜色字面量、无散落字号字面量；token 定义处除外 | 命中即退回，记录行号 | 待复核 |
| SV-09 | 字号不随密度变化 | §6 L100（"字号不随密度变化，16px 正文为硬约束"） | 紧凑 / 标准 / 舒适三档分别 offscreen 读正文字号；比对是否均为 16 | 命令输出 txt + 三档截图 | 三档正文字号一致 = 16；密度只改间距 / 内边距 / 高度 | 退回重跑 | 待复核 |
| SV-10 | 字体族 fallback 链 | §2 L40；tokens.json `typography.font_ui` / `font_mono`；tokens.css `--aw-font-ui` / `--aw-font-mono` | 读取全局与组件字体族；比对 fallback 链顺序：UI `Microsoft YaHei UI → Segoe UI Variable Text → Segoe UI`；等宽 `Cascadia Code → Consolas → JetBrains Mono`；不打包自定义字体 | 源码行号 + 命令输出 txt | 链序与 spec 一致；无新增打包字体 | 退回重跑 | 待复核 |
| SV-11 | 页面左右 padding 24（标准档） | §3 表"页面左右 padding"；§6；tokens.json `layout.page_padding_x.standard=24`；tokens.css `--aw-pad-x:24px` | offscreen 读外层布局 `contentsMargins()`；截图量测内容列与窗口左右缘距离；另测紧凑 20 / 舒适 32 | 命令输出 txt + 三档截图 | 标准档 = 24；紧凑 20、舒适 32 | 退回重跑 | 待复核 |
| SV-12 | 辅助 / 时间 / 指标字号区间 | §2 表"时间 / 运行指标 12.5（区间 12–13）"；tokens.json `typography.timestamp` / `metric.size=12.5` | 采样时间戳、耗时、工具参数摘要三处，读字号；核对字重 500、行高 18 | 命令输出 txt + 截图 | 指标类字号落在 12–13 区间，基准 12.5；字重 / 行高与 spec 一致 | 退回重跑 | 待复核 |
| SV-13 | 正文对比度 ≥ 4.5:1 | §4 L64；tokens.json `rules.min_body_contrast_light/dark` | 采样正文颜色与对话背景色，按 WCAG 相对亮度公式计算对比度（脚本输出比值）；Light / Dark 各采样正文、辅助文字 | 计算输出 txt/json | 正文对 chat_bg ≥ 4.5:1；辅助文字口径按 spec 推导值，不达标的条目单列退回 | 不达标即退回，记录比值 | 待复核 |

**附 A：SV-07 逐字核对表（16 项）**

| # | 主题 | 语义键 | 期望值（逐字） | 实测值 | 证据定位 | 状态 |
|---|---|---|---|---|---|---|
| 1 | Light | chat_bg | `#FFFFFF` | 待复核 | 待复核 | 待复核 |
| 2 | Light | nav_bg | `#F7F8FA` | 待复核 | 待复核 | 待复核 |
| 3 | Light | bubble_user | `#F0F2F5` | 待复核 | 待复核 | 待复核 |
| 4 | Light | border | `#E2E5E9` | 待复核 | 待复核 | 待复核 |
| 5 | Light | text | `#202124` | 待复核 | 待复核 | 待复核 |
| 6 | Light | text_secondary | `#646B76` | 待复核 | 待复核 | 待复核 |
| 7 | Light | brand | `#557C16` | 待复核 | 待复核 | 待复核 |
| 8 | Light | brand_accent | `#C8F26B` | 待复核 | 待复核 | 待复核 |
| 9 | Dark | chat_bg | `#181A1F` | 待复核 | 待复核 | 待复核 |
| 10 | Dark | nav_bg | `#131519` | 待复核 | 待复核 | 待复核 |
| 11 | Dark | bubble_user | `#282B32` | 待复核 | 待复核 | 待复核 |
| 12 | Dark | border | `#363A42` | 待复核 | 待复核 | 待复核 |
| 13 | Dark | text | `#F0F1F3` | 待复核 | 待复核 | 待复核 |
| 14 | Dark | text_secondary | `#A1A7B3` | 待复核 | 待复核 | 待复核 |
| 15 | Dark | brand | `#C8F26B` | 待复核 | 待复核 | 待复核 |
| 16 | Dark | selected | `#252E1D` | 待复核 | 待复核 | 待复核 |

### 3.2 MS 组：消息组件 / 错误卡 / 三类区分 / 流式滚动 / Markdown 渲染

> Markdown 渲染基线探针：`artifacts/acceptance/ui-v3-chat/G0-r2/qt-markdown-probe.py`（offscreen `QTextDocument.setMarkdown`）、`qt-markdown-probe.txt`（计数与 PASS/FAIL）、`qt-markdown-dump.html`（导出结构）。Qt 6.12.0 原生口径（探针实测，待 R 复跑）：H1–H6 / 粗斜 / 行内代码 / 列表 / 表格 / 链接 / hr / 图片语法可用；引用块不支持（降级缩进段）；代码块无容器无着色；表格无完整 th 语义；链接色硬编码 `#0000ff`。Pygments 2.21.0 已锁入 `requirements.lock`，src 当前未引用；无第三方 markdown 库。

| ID | 条目 | 规范出处 | 判定方法 | 证据形式 | 通过标准 | 失败处置 | 状态 |
|---|---|---|---|---|---|---|---|
| MS-01 | 用户气泡宽度上限 76%，不撑满 | §5.2"用户消息：右侧气泡，宽度上限 = 内容列宽度的 76%" | 构造长文本用户消息，offscreen 读气泡宽度 / 内容列宽度比值；截图采样 | 命令输出 txt + 截图 | 气泡宽度 ≤ 内容列 76%；右侧对齐；不撑满整列 | 退回重跑 | 待复核 |
| MS-02 | 助手消息结构：头像 + 名称 + 元信息 + 状态点 | §5.2"头像 32×32 + 名称 15px/500 + 路由/模型元信息 14px + 执行状态点" | offscreen 逐项核对子控件存在性、字号 / 字重；截图对照 | 命令输出 txt + 截图 | 四要素齐备；名称 15/500、元信息 14；状态点与 `component_states.assistant` 状态集合对应 | 缺要素或规格不符即退回 | 待复核 |
| MS-03 | ErrorCard 固定四段结构 | §5.3；tokens.json `component_states.error_card` | 构造认证失败 / 普通错误两类样本，截图展开与折叠两态；逐段核对：①中文简述 ②错误码（等宽 12px）③可执行修复动作（无后端能力时为说明文本，非假按钮）④技术详情（默认折叠，含 request id / 时间 / 精简堆栈） | 双态截图 + 源码行号 | 四段齐全且顺序固定；错误码等宽 12px；详情默认折叠；无后端能力处不渲染可点按钮 | 缺段 / 顺序错 / 假按钮即退回 | 待复核 |
| MS-04 | 三类消息可区分，样式语义不混用 | §5.2"`model_reply` / `runtime_event` / `system_notice`" | 三类各构造样本，截图并排；核对样式（气泡 / 卡片 / 通知）与语义标签一一对应；检索是否存在一类样式被另一类复用 | 截图 + 源码行号清单 | 三类视觉可区分；样式与语义不混用；runtime_event 不套用户气泡，system_notice 不套工具卡 | 混用即退回 | 待复核 |
| MS-05 | 流式增量渲染，禁止每 token 全量重建列表 | §7.3；tokens.json `rules.no_native_markdown_rebuild` | 接真实（或隔离演示库）流式序列，过程中记录消息控件实例身份（`objectName` / 指针 / 重建计数）；核对增量只更新当前流消息控件；现状锚点：components.py L653–680 `set_data()` 全量 `clear()` 重建、L700–705 `update_stream()` 无流标签时回落全量重建（待复核） | 运行日志 txt（实例计数 / 重建次数）+ 流式过程录屏 | 流式期间既有消息控件不被销毁重建；每 token 不触发整列表 `clear()`；无流标签回落路径不得导致全量重建 | 出现全量重建即退回 | 待复核 |
| MS-06 | 上滚不强制滚底；上滚超 8px 显示"回到底部"浮标 | §7.4；tokens.json `rules.sticky_bottom` | 流式推进中手动上滚超过 8px，观察视口位置；核对无强制 `scroll_bottom()`；浮标出现条件与点击回落行为录屏；现状锚点：components.py L707–712 `scroll_bottom()` 无上滚判断（待复核） | 录屏 + 源码行号 + 滚动位置日志 | 上滚后不被自动拉回底部；超阈值显示浮标；点击浮标才回到底部 | 强制滚底即退回 | 待复核 |
| MS-07 | 未实现能力不渲染为可点击控件 | §5.2"未实现的能力不渲染"；§7.5；tokens.json `rules.no_fake_affordance` | 枚举操作栏 / 工具栏控件，逐项核对后端能力是否存在；灰按钮、禁用态、假路由逐一登记；对照 `adapters/registry.py` 等真实注册面 | 控件清单 txt + 截图 | 无后端能力的项不渲染为可点击控件；不出现灰按钮假装可用；文案标注"暂不可用"而非假 affordance | 发现假控件即退回 | 待复核 |
| MS-08 | 操作栏默认 40% 不透明度，hover 100% | §5.2 | 截图采样操作栏常态与 hover 态不透明度；源码核对透明度实现 | 双态截图 + 源码行号 | 常态 40%、hover 100%；时间 / 复制 / 重试 / 分支同规则 | 不符即退回 | 待复核 |
| MS-09 | ToolCard 结构与规格 | §5.4；tokens.json `component_states.tool` | 采样运行中 / 完成 / 失败 / 待审批四态；核对头部：状态图标 + 工具名 14/500 + 参数摘要等宽 12px + 状态 + 耗时 12.5px + 展开箭头；展开区分区 / tab，等宽 14px，最大高度 320 滚动；Diff 型 `+/-` 着色 + 行号 + 统计 | 多态截图 + 源码行号 + 命令输出 | 头部要素齐全；字号 / 高度 / 滚动上限符合 spec；Diff 行着色与统计存在 | 缺要素 / 超限即退回 | 待复核 |
| MS-10 | 完整堆栈不作为普通消息渲染；堆栈限高折叠 | §5.3；§7.2 | 构造含长堆栈的错误样本；核对堆栈仅在 ErrorCard 展开区、限高滚动；检索普通消息路径是否直接渲染异常对象 | 截图 + 源码行号 | 聊天消息流中无完整堆栈；展开区限高可滚动 | 违规渲染即退回 | 待复核 |
| MS-11 | SessionHeader 单行；同一状态只出现一次 | §5.1 | 截图标题栏；核对标题 20/600 + 路由徽标 + 状态胶囊 + 指标在单行；同一状态不在页面别处重复出现 | 截图 + 源码行号 | 单行排布；状态文案页面内唯一；无并列多组零碎状态文本 | 不符即退回 | 待复核 |
| MS-12 | Markdown 元素覆盖：H1–H6 / 粗体 / 斜体 / 行内代码 / 有序·无序列表 / 代码块 / 链接 / 分隔线逐项渲染正确 | §5.2 消息渲染；spec §0 保留 PySide6；探针基线 `G0-r2/qt-markdown-probe.py` L10–44 fixture | 固定 fixture markdown（九类元素齐备），offscreen 实例化统一消息渲染组件，导出 document HTML 结构并 `grab()` 截图；逐项核对元素节点与层级；探针计数基线：h1–h6 各 3、ul 4、ol 5、li 21、table 2、a 3、hr 3、pre 5、img 1（probe.txt L17–38） | 结构导出 html/txt + 截图 + 源码行号 | 九类元素逐项渲染正确，层级与顺序符合 fixture；原生缺口（引用块 / 代码块容器 / 表格 th 语义 / 链接色）按 MS-13 / MS-14 / MS-15 后处理补齐；链接不得沿用原生 `#0000ff`（dump.html L43） | 缺项登记元素名与 dump 定位，退回 | 待复核 |
| MS-13 | 表格渲染：表头 / 单元格 / 边框 / 内边距可读 | §5.2 可读性；探针 table=2、th=1、td=14（probe.txt L26–28）；Qt 原生无完整 th 语义 | fixture 含多行多列表格；offscreen 导出结构 + 截图；核对表头、单元格、边框、内边距；原生 th 缺口由后处理样式补齐 | 结构导出 + 截图 + 源码行号 | 表头与单元格可读、边框可见、内边距均匀；表头样式经后处理补齐，不依赖原生 th 语义 | 不可读 / 无边框 / 内边距缺失即退回 | 待复核 |
| MS-14 | 引用块：左竖线 / 背景 / 缩进样式 | §5.2；探针 blockquote=0（probe.txt L25），原生降级为缩进段 | fixture 含 `>` 引用块；核对左竖线、区分背景、缩进；原生缺口需自绘后处理 | 截图 + 结构导出 + 源码行号 | 引用块具备左竖线 + 区分背景 + 缩进；视觉上不与普通段落混淆 | 降级为普通段落即退回 | 待复核 |
| MS-15 | 代码块容器：整块背景 / 边框 / 等宽字体 / 语言标注 / 超长滚动 | §5.4（代码等宽 14px、展开区最大高度 320 滚动）；探针 pre=5 但无容器背景 / 边框 / 着色（probe.txt L38） | fixture 含多语言代码块；核对整块背景、边框、等宽字体、语言标注、超长滚动上限；着色以 Pygments 2.21.0 适配层为准（lock 已锁，src 当前未引用，probe.txt L43） | 截图 + 结构导出 + 适配层源码行号 | 容器五要素齐备；语法着色可选——未着色不算不通过，容器缺失算退回 | 容器缺背景 / 边框 / 等宽 / 滚动上限任一即退回 | 待复核 |
| MS-16 | 复制保留原始 Markdown | §5.2 操作栏；渲染结果与复制内容分离，保留 raw markdown 串 | 程序内读 `QClipboard` 文本，与消息持有的 `self._raw_markdown` 逐字比对；fixture 含表格 / 列表 / 代码围栏；核对剪贴板不含时间、名称、工具卡 | 剪贴板导出 txt + 比对输出 + 源码行号 | 剪贴板文本与 raw markdown 一致（表格 / 列表 / 代码围栏保留）；元数据与工具卡零混入 | 格式丢失 / 混入元数据或工具卡即退回 | 待复核 |
| MS-17 | 流式中复制：复制当前已生成 raw | §5.5 流式；MS-16 复制口径 | 流式未完成时触发复制；读剪贴板内容为当前已生成 raw；核对无异常报错、不含占位文本 / 工具卡 | 录屏 + 剪贴板导出 + 运行日志 | 复制当前已生成 raw；不报错；不含占位串与工具卡 | 报错 / 复制占位或工具卡即退回 | 待复核 |
| MS-18 | 双窗口渲染一致性：主工作台与 FocusWindow 同一 MessageRenderer 输出 | spec §0 重构范围（三组件共用）；统一渲染组件抽象 | 同一 fixture，主工作台与 FocusWindow 分别 offscreen 实例化；导出 document 结构与截图，逐节点 / 像素比对；核对两窗口引用同一渲染类 | 双窗口 dump/html + 截图 + 源码行号（共用类引用） | 两窗口结构导出一致、截图无规格差异；共用同一渲染组件，无两套渲染实现 | 结构 / 截图不一致或存在两套实现即退回 | 待复核 |
| MS-19 | 深色正文对比度 ≥ 4.5:1 | §4 Dark `text #F0F1F3` on `chat_bg #181A1F`；tokens.json `color.dark.text` / `chat_bg`；`rules.min_body_contrast_dark` | 采样 dark 正文与 chat_bg，按 WCAG 相对亮度公式计算对比度；基线 `#F0F1F3` / `#181A1F`；若 C2 裁决改为固定浅色卡片，按裁决后 token 重测 | 对比度计算输出 txt/json + dark 截图 | 正文对 chat_bg ≥ 4.5:1；裁决换色后按新 token 复测仍达标 | 不达标即退回，记录实测比值 | 待复核 |
| MS-20 | 渲染不重建：流式增量期间消息 widget 不被整体重建 | §7.3；tokens.json `rules.no_native_markdown_rebuild`；沿用 MS-05 滚动 / 顺序约束 | 流式增量期间记录消息 widget 实例 id 序列（`objectName` / 指针 / 重建计数）；核对既有 widget 不被整体销毁重建；消息顺序与滚动定位不受影响 | 实例 id 序列日志 txt + 流式录屏 | 增量只更新当前流 widget；无整体重建；既有消息顺序、滚动定位保持 | 出现整体重建即退回 | 待复核 |

### 3.3 CP 组：Composer 尺寸与交互

| ID | 条目 | 规范出处 | 判定方法 | 证据形式 | 通过标准 | 失败处置 | 状态 |
|---|---|---|---|---|---|---|---|
| CP-01 | 输入框最小 / 最大高度 112 / 320（标准档） | §3 表"输入框最小 / 最大高度"；§6；tokens.json `sizes.composer_min_height.standard=112` / `composer_max_height.standard=320`；tokens.css `--aw-composer-min/max` | offscreen 从空内容逐行输入到超长，记录输入框高度曲线；核对下限 112、上限 320，超出后内部滚动；另测紧凑 96/260、舒适 128/360 | 高度记录 txt + 截图 | 标准档 112/320；增长自适应；触顶后内部滚动而非继续撑高；另两档符合 §6 | 不符即退回 | 待复核 |
| CP-02 | 发送按钮 40×40，图标 18 | §3 表"发送按钮"；tokens.json `sizes.send_button=[40,40]`、`icon=18` | offscreen 读按钮 `size()` 与图标 pixmap 尺寸；截图采样 | 命令输出 txt + 截图 | 按钮 40×40；图标 18；现状锚点 components.py L737 为 30×30、图标 16（待复核） | 不符即退回 | 待复核 |
| CP-03 | 工具栏按钮 32×32 | §3 表"工具栏按钮"；tokens.json `sizes.toolbar_button=[32,32]` | 逐个核对附件 / 目录 / 权限 / 模型 / 引用按钮尺寸 | 命令输出 txt + 截图 | 工具栏按钮 32×32 | 不符即退回 | 待复核 |
| CP-04 | 输入框文本 16px / 行高 24 | §2 表"输入框文本"；tokens.json `typography.composer`；tokens.css `--aw-text-composer` / `--aw-leading-composer` | offscreen 读输入框字号与行高；现状锚点 components.py L733 `font-size:12.5px`、L730 `setFixedHeight(48)`（待复核） | 命令输出 txt + 源码行号 | 字号 16、行高 24、字重 400 | 不符即退回 | 待复核 |
| CP-05 | 输入框圆角 16 | §3 表"输入框圆角"；tokens.json `shape.composer_radius=16`；tokens.css `--aw-radius-composer` | 源码检索圆角值；截图四角采样 | 源码行号 + 截图 | 圆角 = 16；现状锚点 L726 为 14px（待复核） | 不符即退回 | 待复核 |
| CP-06 | Enter 发送 / Shift+Enter 换行；空输入 disabled | §5.5 | 录屏：空态按钮 disabled；输入单行 Enter 发送且文本清空；输入中 Shift+Enter 插入换行不发送；核对空文本不触发提交 | 录屏 + 状态日志 | 行为与 spec 一致；空输入发送键 disabled；Shift+Enter 不提交 | 不符即退回 | 待复核 |
| CP-07 | 流式中发送键变为"停止" | §5.5；tokens.json `component_states.composer.streaming_locked` | 进入流式后观察按钮形态 / 文案 / 动作；点击触发停止而非再次提交 | 录屏 + 状态日志 | 流式态按钮呈现停止语义；空输入与流式态禁用规则不冲突 | 不符即退回 | 待复核 |
| CP-08 | 草稿持久化：切会话 / 切窗口不丢 | §5.5 | 输入未提交文本，切换会话再切回；关闭窗口重开同会话；核对草稿保留 | 录屏 + 持久化存储检索输出 | 草稿在切会话 / 重开后保留；机制说明入台账 | 丢失即退回 | 待复核 |
| CP-09 | 输入框最大宽度 960，与对话列同中线 | §3 表"输入框最大宽度"；tokens.json `layout.composer_max_width=960` | 宽屏下读 Composer 最大宽度与水平中线，与 ChatView 内容列比对 | 命令输出 txt + 截图 | 最大宽 960；两列同一中线对齐 | 不符即退回 | 待复核 |

### 3.4 IME 组：输入法矩阵（条目索引，矩阵见 §5）

| ID | 条目 | 规范出处 | 判定方法 | 证据形式 | 通过标准 | 失败处置 | 状态 |
|---|---|---|---|---|---|---|---|
| IME-01 | 首字符进入组词：预编辑期隐藏 placeholder | §5.5"IME 契约"；tokens.json `rules.placeholder_vs_preedit` | 矩阵每格录屏：输入首字母触发组词，观察编辑区不绘制 placeholder，预编辑串可见 | 录屏（含画面节点 N1） | preedit 期间 placeholder 不可见；组词串正常上屏 | 退回该格，补录屏 | 待复核 |
| IME-02 | 候选确认 Enter 不发送 | §5.5；§7.1 | 组词未确认时按 Enter 选中候选；核对消息列表不新增消息、文本留在编辑区 | 录屏（节点 N2）+ 消息计数日志 | Enter 在候选确认期只 commit 文本，不触发 `submitted` | 误发送即退回 | 待复核 |
| IME-03 | Esc 取消组词后空输入恢复 placeholder | §5.5 | 组词中按 Esc 取消预编辑；核对编辑区为空且 placeholder 恢复 | 录屏（节点 N3） | Esc 后预编辑串清除；空态 placeholder 重新出现 | 不恢复即退回 | 待复核 |
| IME-04 | 输入法切换过程文本状态正确 | §5.5 | 组词中 / 有文本时在三输入法间切换；核对文本不丢、不串码、无残留预编辑 | 录屏（节点 N4） | 切换前后文本内容一致；无乱码残留 | 退回该格 | 待复核 |
| IME-05 | 失焦与重聚焦同步正确 | §5.5 | 编辑中点击外部失焦，再点回输入框；核对文本、光标、候选窗状态 | 录屏（节点 N5） | 失焦清空候选窗；重聚焦后文本与光标位置正确 | 不符即退回 | 待复核 |
| IME-06 | 粘贴 / 撤销 / 清空 / 多行 | §5.5；§3 输入框自适应 | 粘贴长文本、Ctrl+Z 撤销、清空按钮、Shift+Enter 多行；核对高度自适应与内容正确 | 录屏（节点 N6） | 四类操作行为正确；多行高度按 CP-01 规则增长 | 不符即退回 | 待复核 |
| IME-07 | 候选窗跟随光标 | §5.5"候选窗口跟随光标" | 改变光标位置（行首 / 行中 / 多行末尾），观察候选窗定位 | 录屏（节点 N7） | 候选窗跟随当前光标位置，不漂移到固定角落 | 不跟随即退回 | 待复核 |
| IME-08 | 禁止规避手段处理 IME 重叠 | §7.1 | 源码检索禁用输入法、强制 commit、定时清空、遮盖文字、隐藏 placeholder 等实现；复核录屏未跳过真实组词过程 | 源码检索输出 txt + 录屏 | 无 §7.1 所列规避实现；证据为真实 IME 交互 | 命中规避即整条退回 | 待复核 |

### 3.5 EN 组：工程纪律

| ID | 条目 | 规范出处 | 判定方法 | 证据形式 | 通过标准 | 失败处置 | 状态 |
|---|---|---|---|---|---|---|---|
| EN-01 | 不改 Runtime / 数据库 / Adapter / 投递协议 | spec §0 技术路线与非目标；AGENTS.md §3 模块边界 | `git diff --stat` 与逐条路径核对；改动文件白名单仅限 `ui/` 三组件 + token 层 + 本监督文档；检索 `runtime/`、`storage/`、`adapters/`、`messaging/`、迁移脚本是否被改 | diff --stat 输出 txt + 路径清单 | 白名单外零改动；无 schema 迁移、无 Adapter 接口变化、无消息投递协议变化 | 越界改动即退回，逐文件登记 | 待复核 |
| EN-02 | 不引入重型 UI 依赖，不替换 PySide6 路线 | §7.7；spec §0 技术路线 | 核对 `requirements.lock` / 导入语句；无 QML、无第三方富文本框架、无新 UI 重型依赖 | diff 输出 + 导入检索 txt | 技术栈仍为 PySide6 6.12.0 + qasync 0.28.0；新增依赖为空 | 违规引入即退回 | 待复核 |
| EN-03 | 改动面仅限 spec 三组件 + token 层 | spec §0 重构范围（ChatView / MessageWidget 含 ToolCard/ErrorCard/SystemNotice / Composer 含 SessionHeader） | `git diff --stat` 按目录归并；逐条列出改动文件与组件归属 | diff --stat txt | 改动文件均可归入三组件或 token 语义层；无关工程文件零改动 | 越界即退回 | 待复核 |
| EN-04 | 无 Mock 端到端冒充；证据来自真实窗口 | AGENTS.md §6 验收红线；spec §0 | 核对证据脚本连接的是真实 Qt 窗口 / 隔离演示库；Mock 仅出现在单元测试；证据中状态来自真实 turn 状态 | 证据脚本 + 运行日志 | 端到端证据无 Mock 结果充当验收；HTTP 200 不作为模型能力证明 | 发现冒充即退回 | 待复核 |
| EN-05 | 现状源码锚点对照（基线，非通过项） | 基线锚点清单见 §6，落笔前由 R 再核对 | R 逐条打开源码核对行号与现状描述是否一致；锚点清单见 §6 | 源码行号核对输出 txt | 锚点与现状一致；现状问题在对应 SV/MS/CP/IME 条目中复测，本条目不记准出 | 锚点漂移即更新台账并标注 | 待复核 |
| EN-06 | 测试基线绿 | AGENTS.md §4 开发命令；§6 红线 | 在工作树跑 `.\.venv\Scripts\python.exe -m pytest -q`；留存完整输出 | pytest 输出 txt | 基线测试全绿；新增 UI 测试不使用 Mock 充当端到端 | 失败即退回，记录失败用例 | 待复核 |
| EN-07 | 不新增未锁定重型依赖；markdown 解析优先 Qt 原生子集 | §7.7；spec §0 技术路线；`requirements.lock` | `git diff requirements.lock` 核对依赖增减；`Select-String` / Grep 检索第三方 markdown 库（mistune / commonmark / markdown-it / markdown 等）import；Pygments 2.21.0 为已锁定工具（lock 已含，src 当前未引用，probe.txt L43） | lock diff 输出 + import 检索 txt | 无未锁定新依赖；无第三方 markdown 库引入；语法高亮仅经锁定的 Pygments；解析优先 Qt 原生子集 | 引入未锁定依赖 / 第三方 markdown 库即退回 | 待复核 |

---

## 4. 证据组织

### 4.1 目录与命名

```text
artifacts/acceptance/ui-v3-chat/
  <gate>/<item-id>/
    <item-id>_<view>_<theme|density>.<png|mp4|txt|json>
```

- 截图：`QWidget.grab()` 真实窗口 / offscreen 控件导出，不接受 HTML 原型图冒充 Qt 界面。
- 录屏：覆盖交互过程，文件可读、可拖动进度条定位节点；不接受剪辑跳步后的单段拼接。
- 命令输出：保留原始 stdout/stderr，不手抄数值。
- 每个证据文件在台账登记相对路径与 `Get-FileHash` SHA256。

### 4.2 截图基线参考

既有只读参考：`docs/design/ui-v2/app-shots/README.md`（真实窗口 grab、隔离演示库、多分辨率检查的组织方式）；`artifacts/acceptance/session_centric/R6_FINAL.md`（复核—退回—复验记录写法）。本批证据按"每 session / 每阶段一行"登记到 `supervision/ROUND-LEDGER.md`。

---

## 5. IME 测试矩阵

### 5.1 被测环境

| 维度 | 取值 |
|---|---|
| 输入法 | 微软拼音、搜狗输入法、微信输入法 |
| DPI 缩放 | 100%、125%、150%、200% |
| 场景 | S1 首字符进入组词；S2 候选确认 Enter 不发送；S3 Esc 取消后恢复 placeholder；S4 输入法切换；S5 失焦与重聚焦；S6 粘贴 / 撤销 / 清空 / 多行；S7 候选窗跟随光标 |

### 5.2 P0 必测（全矩阵）

- 范围：3 输入法 × 4 DPI × 7 场景 = 84 格，逐格出判定记录。
- 每格记录：输入法版本、DPI 实测值、场景编号、录屏路径与哈希、对应 IME 条目 ID、实测现象、R 裁决。
- 录屏要求：每输入法 × DPI 组合可合并为一段连续录屏覆盖 7 个场景，时长 ≥ 90 秒；单场景失败补录该格独立片段 ≥ 20 秒。
- 必须出现的画面节点：
  - **N1**：编辑区内可见组词预编辑串，placeholder 已隐藏。
  - **N2**：候选词列表可见，按 Enter 后候选上屏，消息列表计数不增加。
  - **N3**：Esc 后预编辑串消失，placeholder 文字重新出现。
  - **N4**：输入法切换前后编辑区文本对照一致，无乱码 / 残留。
  - **N5**：失焦时候选窗关闭；重聚焦后文本与光标在位。
  - **N6**：粘贴长文本后多行可见；撤销一步文本回退；清空后 placeholder 恢复；Shift+Enter 产生换行。
  - **N7**：光标位于行首 / 行中 / 多行末尾时，候选窗分别跟随到对应光标下方。

### 5.3 P1 抽测

- 范围：在 P0 之外，每款输入法抽测 2 个非 100% DPI 组合的补充场景：长文本自动换行后候选跟随、中英混输、符号 / 全角字符输入。
- 抽测结果记录在台账 P1 区；任一抽测暴露问题，升级为 P0 补测相邻格。

### 5.4 状态与裁决

- 84 格 P0 全部有记录且 R 裁决为准出，G2 方可准入；缺格按退回处理。
- DPI 实测值以系统显示缩放设置为准，记录时注明逻辑像素与物理像素口径。

### 5.5 不可接受的规避证据（命中即退回）

1. 禁用输入法、直接敲英文 / 字母冒充组词过程。
2. 强制 `commit`、定时清空文本、遮盖文字、用隐藏 placeholder 等方式掩盖重叠。
3. 录屏剪辑跳过组词 → 候选确认 → 提交判定的关键节点。
4. 单一 DPI 或单一输入法结果推断全矩阵。
5. 以静态截图代替交互场景录屏（IME-02 / 03 / 05 / 07 必须有动态过程证据）。
6. 证据文件无法复现命令或未登记哈希。

---

## 6. 现状源码锚点（复核前再核对，EN-05 基线）

> 以下为整改前现状定位，仅作 R 复测锚点；不代表任何条目已通过。

| 锚点 | 文件 | 行号（待复核） | 现状描述 |
|---|---|---|---|
| Composer 类 | `src/agent_workbench/ui/components.py` | L715 起 | `Composer` 定义 |
| 输入控件 | 同上 | L728 | `QPlainTextEdit` |
| placeholder | 同上 | L729 | `setPlaceholderText` |
| 输入框固定高度 | 同上 | L730 | `setFixedHeight(48)` |
| 输入框字号 | 同上 | L733 | `font-size:12.5px` |
| 事件过滤器安装 | 同上 | L735 | `installEventFilter` |
| 发送键尺寸 | 同上 | L737 | 30×30 |
| 回车判定 | 同上 | L781–788 | `eventFilter` 仅判 `Key_Return/Key_Enter` 且非 Shift 即 `_submit()` 并 `return True`；全类无 `inputMethodEvent` 重写、无 `preeditString` 判断 |
| 全量重建 | 同上 | L653–680 | `set_data()` 全量 `clear()` 后重建 |
| 流式更新 | 同上 | L700–705 | `update_stream()` 每 token 调 `scroll_bottom()`；`_stream_label` 为 None 时回落 `set_data` 全量重建 |
| 滚底 | 同上 | L707–712 | `scroll_bottom()` 无上滚判断 |
| MessageWidget | 同上 | L464–518 | 用户卡片 radius 10、padding 12/9/12/10；助手仅 9.5px"助手"标签，无头像 / 模型 / 状态；时间 9px；复制 9px |
| ToolCard | 同上 | L526–596 | 头 32 高、工具名 10.5px、参数 9.5px、耗时 9px、body 固定高度 |
| ChatView | 同上 | L618–644 | maxWidth 860、spacing 12、margins 18/12/18/8 |
| 全局基准 | `src/agent_workbench/ui/design.py` | L83–87 附近 | 全局 QSS 基准 `font-size:13px` |
| token 表 | 同上 | L11 / L46 起 | `DARK` / `LIGHT` 扁平 token 表 |
| 主窗口挂载 | `src/agent_workbench/ui/main_window_v2.py` | L161 / L167 | `ChatView()` / `Composer()` |
| 聚焦窗挂载 | `src/agent_workbench/ui/focus_window_v2.py` | L136 / L142 | `ChatView()` / `Composer()` |

---

## 7. 红线（与 spec §7、AGENTS.md §6 对齐）

1. 禁止执行者自评通过；任何条目状态未经 R 重跑不得记为准出。
2. 禁止 Mock 结果充当端到端验收；禁止 HTTP 200 当作模型能力验证。
3. 禁止把未实现后端能力显示为可点击控件。
4. 禁止每 token 重建整个消息列表；禁止上滚时强制滚底。
5. 禁止组件内散落硬编码颜色 / 字号。
6. 禁止改动 Runtime / 数据库 / Adapter / 投递协议；禁止引入 A2A、MCP、独立 Web 后端或重型 UI 依赖。
7. 禁止在日志、数据库明文、导出配置或证据文件中出现 API Key。
8. 本轮不修改 `AGENTS.md`，不提交 Git；修订建议见 `AGENTS-CONFLICT.md`，待 U 确认后另行处理。
