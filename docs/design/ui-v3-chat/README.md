# AgentWorkbench · Chat UI V3（设计阶段交付索引）

> 阶段：**G0 设计基线**（未写业务代码、未改 Runtime/数据库/Adapter、未提交 Git）
> 规范事实来源：[`spec/DESIGN-SPEC.md`](spec/DESIGN-SPEC.md) + `spec/tokens.json` + `spec/tokens.css`
> 复核结论：`supervision/ROUND-LEDGER.md` 的 R01（退回）→ R02（复跑）

## 1. 交付物

| 交付 | 路径 | 说明 |
|---|---|---|
| 高保真原型 | `prototype/index.html` | 单文件、零外链、离线可运行；浅/深/跟随系统 + 紧凑/标准/舒适；可输入、可展开错误详情、流式与上滚演示、IME 预编辑模拟 |
| 渲染脚本 | `prototype/render.py` | playwright 可重复运行，输出 10 张截图与布局实测 |
| 真实渲染截图 | `screenshots/*.png`（10 张） | 含 1440×900 双主题、1280×800、125% DPI、Composer 三态、Diff 工具卡、错误卡展开、流式上滚 |
| 截图验收对照 | `screenshots/README.md` | 逐张对应规范条款与"证明了什么" |
| 源码根因报告 | `ROOT-CAUSE.md` | 证据表逐条 `文件:起止行` + 代码摘录 + 严重度 |
| 重构方案与计划 | `REFACTOR-PLAN.md` | P1 IME → P2 Composer → P3 消息渲染 → P4 token 统一；含接口变化、回滚点、spec 映射 |
| 监督与验收体系 | `SUPERVISION.md` | 41 条清单（SV/MS/CP/IME/EN）、G0–G4 gate、IME 84 格矩阵、三角色隔离 |
| 双轮台账 | `supervision/ROUND-LEDGER.md` | 已写入 R01/R02 实测记录与 2 条退回闭环 |
| 纪律冲突说明 | `AGENTS-CONFLICT.md` | 逐字引用 AGENTS.md L23/L26，两版修订文本，待用户确认 |

## 2. 四个核心结论

1. **IME 重叠是事件链缺失，不是样式问题**：`components.py:715–788` 的 `Composer` 无 `inputMethodEvent` 重写、无 `preeditString`/`commitString` 读取、无 `inputMethodQuery`（全仓库零命中）。placeholder 只按 `QTextDocument` 是否为空绘制，预编辑文本不进 document，于是同点重叠；`eventFilter`（L781–788）拦截 Enter 前不判组词状态，中文候选确认的 Enter 会被吞掉并触发 `_submit()`。
2. **错误卡不需要动 Runtime 就能做**：失败轮次已由 `session_worker.py:740–746` 写入 `role=system, kind=note`（`_exception_chain` 在 L817–830），UI 侧 `ChatView.set_data()`（L663–667）读了 `kind` 却只用于过滤工具消息，随后把异常链交给同一个 12.5px 正文 `QLabel`。按 `role+kind` 映射到 `ErrorCard` 即可，不需要迁移。
3. **流式与滚动是两个独立缺陷**：`set_data()`（L653–680）全量 `clear()` 重建；`update_stream()`（L700–705）每 token 调 `scroll_bottom()`，而 `scroll_bottom()`（L707–712）无上滚判断 → 用户回读历史被打断。
4. **视觉是"全局 13px + 组件 9–12.5px 硬编码"叠加**：`design.py:83–87` 全局 QSS 13px、`design.py:315–318` 应用字体 13px，再叠 `components.py` 里散落的 9/9.5/10/10.5/12.5px，才出现整屏发灰、层级扁平。

## 3. 独立复核结论（R02，可复现）

量测脚本与输出：`artifacts/acceptance/ui-v3-chat/G0-r2/qc-measure.jsonl`（playwright `getBoundingClientRect` / `getComputedStyle`，4 组主题×密度）。

| 项 | 实测 |
|---|---|
| 正文 / 行高 | 16px / 28px |
| 输入框文本 / 行高 | 16px / 24px |
| 内容列 / 输入框最大宽 | 960px（1440 与 1280 视口均 960，`scrollW == innerW` 无横滚） |
| 消息间距 | 30 / 24 / 36 |
| 用户气泡 | 圆角 16、内边距 12×14、宽度占列 56%（上限 76%） |
| Composer 高度 | 空态 112 / 96 / 128；多行 224（未触顶 320） |
| 发送键 / 头像 | 40×40（空态 disabled）/ 32×32 |
| 色值 | `#FFFFFF` `#F7F8FA` `#F0F2F5` `#181A1F` `#131519` `#282B32` 逐字命中 |

R01 退回两项均已闭环：Composer 空态 234px → 112px；模拟组词开关从产品工具栏移至顶部原型控制条。

## 4. 需要用户确认（G0 冻结前）

1. 配色收口方式：A 新增 chat 语义层（推荐，改动面最小）／B 直接改写 `design.py` 的 LIGHT/DARK（全局一致但会影响壳层其它页面）。
2. 派生色（`code_bg / tool_bg / error_* / success / warning`）是否接受 spec 推导值。
3. 助手消息是否常驻头像 + 模型名（信息密度 vs 简洁度）。
4. 默认密度是否取"标准"。

## 5. 阶段 Gate

`G0 设计冻结`（待用户确认 §4）→ `G1 IME 修复` → `G2 Composer` → `G3 消息体系` → `G4 视觉统一` → `G5 终验（真实窗口截图 + 中文输入法连续录屏）`。
顺序不可颠倒；G1 未准出不进入 G2。真实 IME 矩阵（3 输入法 × 4 DPI × 7 场景 = 84 格）必须在 G2 以实机录屏补齐 — 本轮只有 HTML 交互模拟，**不作为通过证据**。

## 6. 基线漂移提示（重要）

本批文档的源码行号锚定在 **commit `2ae8622` 的 `components.py`**。复核过程中工作树被外部改动（非本批产物所为）：`components.py`、`bridge.py`、`main_window_v2.py` 于 17:44 同时写入，新增 Composer「停止/确认停止」按钮特性（`bind_stop`、`set_activity`、`_render_action`）。后果：

- `Composer` 类仍在 L715，但 `setFixedHeight(48)` 由 L730 → **L731**，`eventFilter` 由 L781–788 → **L843**（+62 行）；
- `ChatView`（L617）、`update_stream`（L700）、`scroll_bottom`（L707）、`MessageWidget`、`ToolCard` 行号未变；
- 结论不受影响：`inputMethodEvent` 仍未重写（全仓库检索零命中），IME 根因成立；
- 进入 P1 前需按 `ROOT-CAUSE.md` 引用的"类名 + 方法名 + 代码摘录"重新锚定行号，并在台账登记本次漂移。本批未回滚该外部改动。
