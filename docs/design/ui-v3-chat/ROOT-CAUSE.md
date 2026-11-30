# Chat UI V3 · 源码根因报告（ROOT-CAUSE）

> 版本：v3.0.0-draft 配套根因报告。规范事实来源：`spec/DESIGN-SPEC.md`（§1 token、§2 字号、§3 尺寸、§4 配色、§5 组件规则、§6 密度、§7 硬禁止项）、`spec/tokens.json`、`spec/tokens.css`。
> 本轮约束：未修改任何 `.py` 源码、未改数据库 / Runtime / Adapter、未提交 Git。
> 核对方式：本报告所有行号均已在当前 `main` 工作树逐条打开源码复核；代码摘录为原文截取（截断处以 `…` 标注）。无法由静态源码确定的 Qt 输入法行为，一律标注 **【待实机验证】**，并给出验证方法。
> 范围边界：仅涉及 `ChatView`、`MessageWidget`（含 `ToolCard`，拟新增 `ErrorCard` / `SystemNotice`）、`Composer`（含拟新增 `SessionHeader`）。Runtime、Adapter、数据库、消息投递、调度逻辑不在本报告缺陷归因范围内。

---

## 1. 结论摘要

1. **IME 重叠与误发送是 P0 缺陷，根因在 `Composer` 未处理输入法事件链。** `Composer` 的编辑框是 `QPlainTextEdit`，全类没有重写 `inputMethodEvent`、没有读取 `preeditString()`、没有重写 `inputMethodQuery`（`components.py:715–788`；全仓库检索 `inputMethodEvent|preeditString|commitString|inputMethodQuery` 零命中）。Qt 的 placeholder 只按 `QTextDocument` 是否为空绘制，预编辑文本不进入 document，因此组词期 placeholder 与预编辑文本在同一光标点重叠；同时 `eventFilter`（`components.py:781–788`）在拦截 Enter 前未判断是否处于组词状态，中文候选确认的 Enter 可能被吞掉并触发 `_submit()`，存在误发送与提交不完整文本的风险。

2. **尺寸与自适应是 P1 缺陷：输入框被固定为单行 48px、12.5px 字号、30×30 发送键，无法随内容增长。** 证据见 `components.py:728–737`；对话列最大宽 860、最小宽 520、消息间距 12、用户气泡圆角 10px、辅助字号 9–10.5px，均偏离 spec §2/§3 的 16px 正文、960 最大宽、16px 气泡圆角、112/320 输入框高度等口径。

3. **流式渲染与滚动是 P1 缺陷：每次 `assistant_delta` 都触发 `scroll_bottom()`，且无"用户已上滚"粘底判断。** `ChatView.update_stream()`（`components.py:700–705`）每收到一个增量就 `scroll_bottom()`；`scroll_bottom()`（`components.py:707–712`）直接把滚动条拉到 maximum。用户向上回读历史时会被强制拽回底部。`set_data()`（`components.py:653–680`）在 `_stream_label is None` 的回落路径上全量 `clear()` 重建，存在整列表重建。

4. **消息语义是 P1 缺陷：异常链路被当成普通聊天正文渲染；助手消息无身份、无模型、无执行状态；工具卡无 diff、无耗时格式化、无待审批态。** 失败轮次经 `session_worker._finalize_failed()` 写入 `role=system, kind=note` 的消息，内容为异常链（`session_worker.py:740–746`、`_exception_chain` `session_worker.py:817–830`）；UI 侧 `ChatView.set_data()` 把所有非工具消息统一交给 `MessageWidget`（`components.py:667`），`MessageWidget` 不区分 `kind`，异常文本与普通正文走同一 12.5px `QLabel` 渲染（`components.py:501–507`）。助手分支仅有 9.5px"助手"标签，无头像 / 名称 / 模型 / 状态（`components.py:514–515`）。

5. **全局基线偏小：全局 QSS 与应用字体均为 13px，叠加组件内散落的 9–12.5px 硬编码字号，导致整屏文字发灰、层级扁平。** `design.py:83–87` 全局 `font-size:13px`；`design.py:315–318` 应用字体 `setPixelSize(13)`；组件内字号以 `setStyleSheet` 字符串散落在 `components.py` 多处（见证据表 C 组）。

---

## 2. IME 重叠与误发送根因（P0）

### 2.1 涉及代码位置

| 位置 | 内容 |
|---|---|
| `components.py:715` | `class Composer(QFrame):`，组件起点 |
| `components.py:728` | `self.input = QPlainTextEdit()` |
| `components.py:729` | `self.input.setPlaceholderText(t("输入任务，Enter 发送，Shift+Enter 换行", …))` |
| `components.py:735` | `self.input.installEventFilter(self)` |
| `components.py:774–779` | `_submit()`：取 `toPlainText().strip()` → 空则返回 → `clear()` → `submitted.emit(text)` |
| `components.py:781–788` | `eventFilter`：`KeyPress` 且 `Key_Return/Key_Enter` 且非 Shift → `self._submit(); return True` |
| `components.py:7` | 导入仅含 `QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal`；未导入 `QInputMethodEvent` / `QInputMethodQueryEvent` |

摘录：

```python
# components.py:728-730
self.input = QPlainTextEdit()
self.input.setPlaceholderText(t("输入任务，Enter 发送，Shift+Enter 换行", "Ask the agent… Enter to send, Shift+Enter for a new line"))
self.input.setFixedHeight(48)
```

```python
# components.py:781-788
def eventFilter(self, obj, event):
    if obj is self.input and event.type() == QEvent.Type.KeyPress:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self._submit()
            return True
    return super().eventFilter(obj, event)
```

全仓库检索（`inputMethodEvent|preeditString|commitString|inputMethodQuery|ImCursorRectangle|QInputMethod`）零命中，确认 **既无预编辑状态维护，也无候选窗定位查询**。

### 2.2 Qt 占位符（placeholder）的绘制条件 —— 已确认机制

以下为 Qt `QPlainTextEdit` / `QTextEdit` 的确定行为（机制层，不依赖具体输入法）：

1. placeholder 文本由编辑器控件在绘制阶段叠加绘制，其可见性判定基于 **`QTextDocument` 的正式文本是否为空**，而不是基于"编辑框当前是否处于可输入状态"。
2. 输入法组词期间，用户敲入的拼音 / 字母序列以 **预编辑字符串（preedit string）** 的形式存在；该文本由输入法组词渲染逻辑单独绘制在光标附近，**不写入 `QTextDocument`**。只有当候选词被确认、文本以 `commitString` 形式提交后，才进入 document 成为正式文本。
3. 因此：组词期 `document` 仍为空 → placeholder 判定为可见 → 与预编辑文本在同一光标位置被分别绘制 → 出现提示词与组词文字重叠。

本组件现状：`setPlaceholderText()` 在 `__init__` 一次性设置（`components.py:729`），之后没有任何代码根据输入状态重新开关 placeholder；可见性完全由 Qt 内部"document 是否为空"决定。这正是 hint 中所述"placeholder 显示逻辑只判断正式文本是否为空"的对应源码事实。

### 2.3 事件链（静态可确认部分）

中文输入在 Qt 下的事件流（机制层确定部分）：

```
键盘/IME 提交按键
  → QGuiApplication 分发输入法事件
  → widget.inputMethodEvent(QInputMethodEvent)
       · event.preeditString()  当前组词串（可被替换/删除）
       · event.commitString()   本轮确认提交的正式文本
  → 组词渲染层单独绘制 preedit（不进 document）
  → 若 document 为空，paintEvent 叠加绘制 placeholder
  → commitString 进入 QTextDocument，正式文本变化，触发 textChanged
```

本组件缺失的环节：

- 未重写 `inputMethodEvent`，`_composing`（组词中）状态从未维护；
- 未在 `super().inputMethodEvent(event)` 前后同步 placeholder 可见性；
- 未重写 `inputMethodQuery`，候选窗位置完全依赖编辑器默认行为，在多行 / 滚动 / 高 DPI 下可能偏离光标；
- `eventFilter` 拦截 Enter 前未读 `_composing`。

### 2.4 `eventFilter` 在组词期拦截 Enter 的危害

`eventFilter`（`components.py:781–788`）对 `Key_Return / Key_Enter` 的处理只看 Shift 修饰符，不区分该 Enter 是"发送消息"还是"确认中文候选词"：

- **误发送风险**：组词过程中按 Enter 确认候选，事件被判定为非 Shift 的 Return → `_submit()` → 若 `toPlainText()` 里恰好已有先前提交的文本（或空文本之外的残留），就会把不完整的一轮内容作为消息发出；`_submit()` 内 `clear()`（`components.py:778`）还会把组词尚未提交的内容一并清掉。
- **吞事件风险**：`return True` 表示事件已被处理，编辑器不再收到该按键；若此时处于组词状态，候选确认链路被打断，可能出现候选词未上屏、组词状态残留。
- **空输入路径**：`_submit()` 开头 `if not text: return`（`components.py:776–777`），空组词时不会 emit，但事件仍被 `return True` 吞掉，组词确认行为同样受影响。

> 说明：Enter 在组词期究竟是"先被 IME 消费"还是"先到达 widget 的 KeyPress"，不同输入法 / Qt 版本存在差异；本报告把"误发送与吞事件"标注为 **由代码路径可推出的风险**，实际触发概率与表现形态属 **【待实机验证】**（见 §2.7）。

### 2.5 候选窗定位与 `inputMethodQuery`

候选窗口需要跟随光标，依赖控件响应 `inputMethodQuery(Qt.ImCursorRectangle / ImSurroundingText / ImCursorPosition / ImAnchorPosition)` 等查询。`QPlainTextEdit` 自身提供基础实现，但在本组件固定高度、多行增长、滚动条出现以及高 DPI 缩放下，若外层布局 / 编辑区几何未正确回传，候选窗可能定位到旧光标位置。当前组件未做任何相关重写或几何校正。**默认行为在 100% DPI 单行下通常可用；125%/150%/200% DPI、多行滚动、窗口缩放后的跟随表现属【待实机验证】。**

### 2.6 失焦 / 重聚焦 / 切换时的状态同步

- 组词中若控件失焦（切窗口、点其他控件），部分输入法会取消组词；此时 `_composing` 若不随 `focusOutEvent` 复位，重聚焦后状态可能卡在"组词中"，placeholder 与发送判定错乱。当前组件未重写 `focusInEvent / focusOutEvent`，也无状态复位逻辑。
- 输入法在英文 / 中文之间切换、粘贴、撤销、清空、多行输入后，placeholder 可见性都应重新按"是否组词中 + document 是否为空"判定；现状只依赖 document 空判，上述边界场景均未覆盖。

### 2.7 不同输入法行为差异 —— 【待实机验证】

以下差异无法仅凭静态源码确定，必须在真实 Windows 11 桌面实测；本报告不把任何一种输入法的事件序列写成确定结论：

| 输入法 | 待验证点 | 验证方法（脚本 / 观察项） |
|---|---|---|
| 微软拼音 | 组词期 `preeditString` 序列；Enter 确认候选时事件先后；Esc 取消后 document 是否回空；候选窗是否跟随光标 | 在 `inputMethodEvent` 内临时打印 `preeditString()` / `commitString()` / 事件类型序列到日志；逐词输入"你好世界"，观察日志与界面重叠 |
| 搜狗输入法 | 组词期是否插入候选浮窗；commit 时机；与系统输入法切换时的状态残留 | 同上日志脚本；切换中 / 英文 / 数字混输；观察失焦再聚焦后 placeholder |
| 微信输入法 | 预编辑样式与上屏时机；候选窗定位 | 同上；重点观察多行输入后候选窗水平位置 |
| 英文 / 数字键盘 | 无组词路径下 Enter 发送、Shift+Enter 换行、粘贴 / 撤销 / 清空是否正常 | 回归现有快捷键行为，确认修复未破坏英文输入 |

验证脚本思路（仅用于实机取证，不进入本轮交付代码）：在编辑框重写 `inputMethodEvent`，把 `event.preeditString()`、`event.commitString()`、`event.type()` 与 `focusIn/focusOut` 时间戳写入临时日志文件；按上述矩阵逐输入法、逐 DPI（100/125/150/200%）采集序列与截图，作为验收证据。

### 2.8 已确认 vs 待验证 分界

**已确认（源码可证）**：组件未重写 `inputMethodEvent` / `inputMethodQuery`；未维护组词状态；`eventFilter` 未判组词即拦截 Enter；placeholder 由 Qt 按 document 空判绘制；预编辑文本不进 document 是 Qt 机制。

**【待实机验证】**：三种中文输入法在组词 / 确认 / 取消 / 切换 / 失焦各阶段的具体事件先后与上屏时机；候选窗在高 DPI 与多行滚动下的定位偏差；重叠在各输入法下的实际视觉形态。

---

## 3. 尺寸与自适应缺陷（P1）

### 3.1 输入框：固定单行、小字号、小按钮

| 位置 | 现状 | 摘录 |
|---|---|---|
| `components.py:730` | `setFixedHeight(48)` | 输入框锁死 48px 高，不随多行内容增长 |
| `components.py:732–734` | `font-size:12.5px`，`padding:2px 2px` | 输入字号低于 spec §2 的 16px/24 行高 |
| `components.py:737` | `self.send.setFixedSize(30, 30)` | 发送键 30×30，低于 spec §3 的 40×40 |
| `components.py:738` | 图标 `icon(..., 16)` | 图标 16px，低于 spec 18px |
| `components.py:723` | `self.setMinimumWidth(480)` | 输入框最小宽 480，窄窗口下无自适应收缩 |
| `components.py:724–727` | 圆角 `14px`，`surface_2` 底 + `line` 边 | 与 spec §3 输入框圆角 16px 不一致 |
| `components.py:745` | 上排 `setContentsMargins(11, 8, 8, 0)` | 内边距硬编码，未接密度 token |
| `components.py:749` | 工具栏 `setContentsMargins(9, 2, 9, 7)`；chip `padding:3px 8px;font-size:9px`（`components.py:757–760`） | 工具栏与 chip 字号 9px，低于 spec 辅助 14px / 指标 12.5px |

窗口侧覆盖的宽度：主窗口 `main_window_v2.py:168` `self.composer.setMaximumWidth(920)`；聚焦窗口 `focus_window_v2.py:143` `self.composer.setMaximumWidth(820)`。两处最大宽不一致，且均未对齐 spec §3 的 960。

### 3.2 对话列宽度与间距

| 位置 | 现状 | 摘录 |
|---|---|---|
| `components.py:627` | `self.column.setMaximumWidth(860)` | 最大宽 860，低于 spec 960 |
| `components.py:628` | `self.column.setMinimumWidth(520)` | 最小宽 520，窄窗口下内容列不会自适应到可用宽度 |
| `components.py:624` | `outer.setContentsMargins(18, 12, 18, 8)` | 页面左右 padding 18，未接密度档位（spec 20/24/32） |
| `components.py:632` | `self.layout.setSpacing(12)` | 消息垂直间距 12，低于 spec §3 的 28–32（标准 30） |

### 3.3 消息气泡与字号

| 位置 | 现状 | 摘录 |
|---|---|---|
| `components.py:477` | 卡片 `setContentsMargins(12, 9, 12, 10)` | 用户气泡内边距 12/9/12/10，低于 spec 12×14（标准） |
| `components.py:512` | `border-radius:10px` | 气泡圆角 10px，低于 spec 16px |
| `components.py:483` | 身份标签 `font-size:9.5px` | 低于 spec Agent 名称 15px/500 |
| `components.py:488` | 时间 `font-size:9px` | 低于 spec 时间 / 指标 12–13px |
| `components.py:495` | 复制按钮 `font-size:9px` | 操作按钮字号过小，无统一操作栏 |
| `components.py:506` | 正文 `font-size:12.5px;line-height:1.65` | 正文 12.5px，低于 spec 16px / 28 行高 |
| `components.py:694` | 流式正文 `font-size:12.5px`；`components.py:691` 头部 9.5px | 流式段同样偏小 |

### 3.4 全局基线字号

- `design.py:83–87`：全局 `QWidget { color: $text; font-family: …; font-size: 13px; }`。
- `design.py:315–318`：`install_theme` 内 `QFont("Segoe UI Variable Text"); font.setPixelSize(13); app.setFont(font)`。
- 组件再以 `setStyleSheet` 覆盖出 9 / 9.5 / 10 / 10.5 / 11.5 / 12.5px 等多档硬编码字号（见证据表 C 组），未形成统一字号 token。

---

## 4. 流式与滚动缺陷（P1）

### 4.1 全量重建路径

`components.py:653–680` `set_data()`：

```python
# components.py:653-657 / 661-672
def set_data(self, messages, tools, stream=""):
    self._messages = messages
    self._tools = tools
    self.clear()
    …
    for message in messages:
        role = str(getattr(message, "role", "assistant"))
        kind = str(getattr(message, "kind", "text") or "text")
        if role == "tool" or kind in ("tool_call", "tool_result"):
            continue
        text = str(getattr(message, "content", "") or "")
        self._add(MessageWidget(role, text, …))
        …
```

- `clear()`（`components.py:646–651`）删除布局内除末尾 stretch 外的全部 widget；`set_data()` 随后逐条重建所有 `MessageWidget` 与 `ToolCard`。
- 触发时机：`message_added` / `turn_finished` 事件后由主窗口 `_load_chat()` 调 `set_data`（`main_window_v2.py:539–542`；`focus_window_v2.py:224–225`）。在一轮结束后整表重建本身可接受，但 `update_stream()` 的回落路径也会调用 `set_data`：

```python
# components.py:700-705
def update_stream(self, text: str) -> None:
    if self._stream_label is not None:
        self._stream_label.setText(text)
        self.scroll_bottom()
        return
    self.set_data(self._messages, self._tools, text)
```

当 `_stream_label is None`（回落分支）时，每个增量都可能走到全量重建，违反 spec §7 第 3 条"禁止每次流式 token 重建整个消息列表"。

### 4.2 强制滚底、无粘底判断

```python
# components.py:707-712
def scroll_bottom(self) -> None:
    def apply() -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
    QTimer.singleShot(0, apply)
```

- `update_stream()` 每收到一个增量就调 `scroll_bottom()`（`components.py:703`）；`set_data()` 末尾也调（`components.py:680`）。
- 没有任何"用户是否已上滚"的判断：既不读滚动条位置，也不记录用户手动上滚阈值，更没有"回到底部"浮标。用户在流式输出过程中向上翻阅历史，会被每个新增量拽回底部，违反 spec §7 第 4 条与 `tokens.json → rules.sticky_bottom`（上滚超过 8px 禁止自动滚底）。

### 4.3 流式正文载体

`_add_stream()`（`components.py:685–698`）用一个 `QLabel` 承载增量文本；`QLabel.setText()` 每次全量替换文本，长消息下排版与选择体验差，且无 Markdown / 代码 / 结构区分能力。

---

## 5. 消息语义缺陷（P1）

### 5.1 异常堆栈走普通消息

数据侧（Runtime，仅作归因说明，不在本轮修改范围）：

```python
# session_worker.py:740-746
def _finalize_failed(self, turn, request, exc: BaseException) -> None:
    message = _exception_chain(exc)
    …
    self.repo.turns.finish(turn.id, TurnStatus.FAILED.value, error=message)
    self._append_note(f"本轮执行失败：{message}", turn_id=turn.id)
```

```python
# session_worker.py:817-830  _exception_chain
while current is not None and len(parts) < limit and id(current) not in seen:
    parts.append(f"{type(current).__name__}: {current}")
    current = current.__cause__ or current.__context__
return redact(" <- ".join(parts))
```

`_append_note()`（`session_worker.py:779–787`）以 `role=system, kind=note` 入库。消息实体字段见 `entities.py:227–236`（`role / kind / content / metadata`），枚举见 `enums.py:25–37`。

UI 侧：

```python
# components.py:661-667
for message in messages:
    role = str(getattr(message, "role", "assistant"))
    kind = str(getattr(message, "kind", "text") or "text")
    if role == "tool" or kind in ("tool_call", "tool_result"):
        continue
    text = str(getattr(message, "content", "") or "")
    self._add(MessageWidget(role, text, …))
```

`ChatView` 只排除了工具类消息，**未按 `kind` / `role` 区分模型回复、运行时事件、系统通知与错误**；`MessageWidget`（`components.py:464–523`）内部也只按 `role` 改标签文字与用户气泡底，system 消息的异常链文本与普通正文共用同一 `QLabel`（`components.py:501–507`），无错误卡、无错误码、无可执行修复动作、无折叠技术详情。这违反 spec §5.3 与 §7 第 2 条。

### 5.2 助手消息无身份与状态

`components.py:514–515`：助手分支 `PlainMessage` 透明无边框；头部仅一个 9.5px"助手"标签（`components.py:481–485`）。无头像（spec §3 32×32）、无 Agent 名称（spec 15px/500）、无路由 / 模型元信息（spec 14px）、无执行状态点。会话级状态另散落在主窗口头部多组 `Pill`（`main_window_v2.py:152–159`），消息级身份缺失。

### 5.3 工具卡信息不足

`ToolCard`（`components.py:526–614`）现状：

| 位置 | 现状 | 缺陷 |
|---|---|---|
| `components.py:559` | 工具名 10.5px/650 | 低于 spec 工具名 14px/500 |
| `components.py:569` | 参数摘要 9.5px 等宽 | 低于 spec 参数 12px 等宽 |
| `components.py:573` | 状态 9px | 低于 spec 状态 / 指标 12.5px |
| `components.py:575–576` | 耗时直接拼 `{duration_ms}ms` | 未格式化为 `0.2s / 4.2s`；无耗时缺失态处理 |
| `components.py:583–589` | 输出为单个 `QPlainTextEdit`，固定高 `min(170, max(44, 20+lines*16))`，10px 等宽 | 无 stdout / stderr / result 分区或 tab；高度随行数算死，超出无内部滚动上限（spec §5.4 最大 320 滚动） |
| `components.py:598–609` | `_output()` 拼接 result_text/stdout/error/stderr，截断 8000 字 | 错误与正常输出混排；无 diff 视图 |
| `components.py:611–614` | `_toggle()` 仅切 `setVisible` + 箭头 | 无 diff 着色、无 `+12 / −3` 统计、无"待审批"态、无输出上限滚动 |
| `components.py:530` | 默认展开仅当 `status in ("failed", "error")` | 未覆盖 `denied / uncertain / awaiting_approval` 等状态（枚举见 `enums.py:40–46`） |

未实现的后端能力是否被渲染为可点击控件：当前 `attach = IconButton("paperclip", 26)`（`components.py:751`）未连接任何槽，属无行为图标；需在重构中按 spec §5.2 / §7 第 5 条处理——未实现能力不渲染为可点击控件，或以禁用 / 说明态呈现。

### 5.4 语义三类区分缺失

spec §5.2 要求显式区分 `model_reply` / `runtime_event` / `system_notice`；现状 `MessageWidget` 构造参数只有 `role, text, created_at`（`components.py:465`），没有 `kind` 入参，语义分类在组件层不存在。

---

## 6. 证据表

> 严重度：P0＝阻塞核心交互 / 数据风险；P1＝显著影响可用性与产品形态；P2＝细节与一致性。
> 摘录为原文节选；行号区间以当前工作树为准。

### A 组 · IME 与输入行为（P0）

| 编号 | 现象 | 代码位置 | 代码摘录 | 直接后果 | 严重度 |
|---|---|---|---|---|---|
| A-1 | 组词期 placeholder 与预编辑文本重叠 | `components.py:728–729` | `self.input = QPlainTextEdit()` / `self.input.setPlaceholderText(...)` | 占位提示仅按 document 空判绘制，preedit 不进 document，同点重叠 | P0 |
| A-2 | 无 `inputMethodEvent` 重写，未维护组词状态 | `components.py:715–788`（全类）；导入 `components.py:7` | 类内无 `inputMethodEvent` / `preeditString` / `commitString` 读写 | 无法在预编辑期隐藏 placeholder，提交 / 取消后也无法重新判定 | P0 |
| A-3 | 未重写 `inputMethodQuery` | `components.py:715–788`（全类）；全仓库检索零命中 | 无 `ImCursorRectangle` 等查询实现 | 候选窗跟随依赖默认行为，高 DPI / 多行下可能偏移【待实机验证】 | P1 |
| A-4 | 组词期 Enter 未判状态即拦截发送 | `components.py:781–788` | `if event.key() in (Key_Return, Key_Enter) and not Shift: self._submit(); return True` | 中文候选确认 Enter 可能被吞并触发 `_submit()`，误发送 / 提交不完整文本 | P0 |
| A-5 | 失焦 / 重聚焦无状态复位 | `components.py:715–788`（全类） | 无 `focusInEvent` / `focusOutEvent` 重写 | 组词中失焦后状态可能残留，placeholder 与发送判定错乱 | P1 |
| A-6 | 发送前清空文本 | `components.py:774–779` | `text = self.input.toPlainText().strip()` … `self.input.clear()` / `self.submitted.emit(text)` | 组词未提交内容随 `clear()` 被清掉；无草稿保留 | P1 |

### B 组 · 尺寸与自适应（P1）

| 编号 | 现象 | 代码位置 | 代码摘录 | 直接后果 | 严重度 |
|---|---|---|---|---|---|
| B-1 | 输入框固定 48px 高 | `components.py:730` | `self.input.setFixedHeight(48)` | 多行内容被压在单行内，无 112/320 自适应 | P1 |
| B-2 | 输入字号 12.5px | `components.py:732–734` | `…padding:2px 2px;color:…;font-size:12.5px;` | 低于 spec 16px/24 | P1 |
| B-3 | 发送键 30×30、图标 16 | `components.py:737–738` | `self.send.setFixedSize(30, 30)` / `icon(..., 16)` | 低于 spec 40×40、图标 18 | P2 |
| B-4 | 输入框最小宽 480 | `components.py:723` | `self.setMinimumWidth(480)` | 窄窗口不收缩 | P2 |
| B-5 | 对话列最大宽 860 / 最小宽 520 | `components.py:627–628` | `setMaximumWidth(860)` / `setMinimumWidth(520)` | 未对齐 spec 960；窄窗口不自适应 | P1 |
| B-6 | 页面左右 padding 18、消息间距 12 | `components.py:624` / `components.py:632` | `setContentsMargins(18, 12, 18, 8)` / `setSpacing(12)` | 低于 spec 24 / 30，密度档位缺失 | P1 |
| B-7 | 用户气泡圆角 10、内边距 12/9/12/10 | `components.py:477` / `components.py:512` | `setContentsMargins(12, 9, 12, 10)` / `border-radius:10px` | 低于 spec 圆角 16、内边距 12×14 | P2 |
| B-8 | 辅助 / 时间 / 按钮字号 9–10.5px | `components.py:483,488,495,559,569,573,576,579` | 如 `font-size:9px;` / `font-size:9.5px;` / `font-size:10.5px;` | 辅助信息对比度过低，层级扁平 | P1 |
| B-9 | 全局基线 13px | `design.py:83–87` / `design.py:315–318` | `font-size:13px;` / `font.setPixelSize(13)` | 整屏字号偏小，组件再叠加更小档 | P1 |
| B-10 | 两处窗口输入框最大宽不一致 | `main_window_v2.py:168` / `focus_window_v2.py:143` | `setMaximumWidth(920)` / `setMaximumWidth(820)` | 同一组件两种宽度，未对齐 960 | P2 |

### C 组 · 流式与滚动（P1）

| 编号 | 现象 | 代码位置 | 代码摘录 | 直接后果 | 严重度 |
|---|---|---|---|---|---|
| C-1 | 回落路径全量重建 | `components.py:700–705` | `if self._stream_label is not None: … return` / `self.set_data(self._messages, self._tools, text)` | 增量为空标签时整表重建 | P1 |
| C-2 | 每增量强制滚底 | `components.py:703` | `self._stream_label.setText(text); self.scroll_bottom()` | 流式期间持续拉底 | P1 |
| C-3 | 无粘底 / 上滚判断 | `components.py:707–712` | `bar.setValue(bar.maximum())` | 用户回读历史被打断；无回到底部浮标 | P1 |
| C-4 | 流式载体为纯 `QLabel` | `components.py:685–698` | `body = QLabel(text)` / `body.setStyleSheet(...font-size:12.5px)` | 无 Markdown / 结构 / 增量排版能力 | P2 |
| C-5 | `set_data` 全量 clear 重建 | `components.py:646–651` / `653–680` | `while self.layout.count() > 1: …deleteLater()` | 每次装载重建全部消息与工具卡 | P2 |

### D 组 · 消息语义（P1）

| 编号 | 现象 | 代码位置 | 代码摘录 | 直接后果 | 严重度 |
|---|---|---|---|---|---|
| D-1 | 异常链作为普通消息入库后普通渲染 | `session_worker.py:740–746` / `components.py:667` / `components.py:501–507` | `self._append_note(f"本轮执行失败：{message}", …)` / `self._add(MessageWidget(role, text, …))` / `body = QLabel(text)` | 堆栈 / 异常链直接进正文气泡，无错误卡与折叠 | P1 |
| D-2 | 助手无头像 / 名称 / 模型 / 状态 | `components.py:514–515` / `components.py:481–485` | `QFrame#PlainMessage{background:transparent;border:none;}` / 仅 `who` 标签 | 助手消息无身份识别 | P1 |
| D-3 | 工具卡无 diff / 分区 / 审批态 / 滚动上限 | `components.py:583–595` / `components.py:598–609` / `components.py:611–614` | 单个 `QPlainTextEdit`；`_output()` 拼接截断 8000；`_toggle` 仅 `setVisible` | 无法区分 stdout/error、无 unified diff、无待审批态 | P1 |
| D-4 | 耗时未格式化 | `components.py:575–576` | `f"{getattr(call, 'duration_ms', '') or ''}ms"` | 直接裸显毫秒，无 `0.2s` 格式化 | P2 |
| D-5 | 未实现附件按钮无行为 | `components.py:751` | `attach = IconButton("paperclip", 26)`（未连接槽） | 图标看似可用但无后端行为，属虚假 affordance 风险 | P1 |
| D-6 | 消息组件无 kind 入参 | `components.py:465` | `def __init__(self, role: str, text: str, created_at: str = "", parent=None):` | 组件层无法区分三类内容 | P1 |

---

## 7. 根因 → 用户可见现象 因果链

| 用户可见现象 | 推出路径（代码 → 行为 → 现象） |
|---|---|
| 中文输入时提示词和拼音 / 候选字叠在一起 | `setPlaceholderText` 一次设置（`729`）→ Qt 按 document 空判绘制 placeholder；preedit 不进 document（Qt 机制）→ 组词期 document 仍空 → placeholder 与组词文本同点绘制 |
| 打中文按回车，消息被误发 / 候选词没上屏 | `eventFilter` 只判 Shift（`783–785`）→ 组词中 Enter 也命中 `_submit()`（`786`）→ 空则返回但事件被 `return True` 吞掉（`787`）；非空则 `clear()` + emit（`778–779`）→ 候选确认被打断 / 不完整文本发出 |
| 输入框只能写一行，多了被压住 | `setFixedHeight(48)`（`730`）→ 布局不给增长空间 → 多行内容压缩在固定高度内 |
| 整屏字小、发灰、层级扁平 | 全局 13px（`design.py:86`、`316`）→ 组件再覆盖 9–12.5px（B-8）→ 正文 / 辅助 / 时间字号差拉不开，对比度偏低 |
| 对话内容两侧留白过大、列偏窄 | 列 `maxWidth 860 / minWidth 520`（`627–628`）+ 页面 margin 18（`624`）→ 内容列未居中撑到 960，两侧空隙比例失调 |
| 流式输出时往上翻历史，被自动拽回底部 | `update_stream` 每增量 `scroll_bottom()`（`703`）→ `scroll_bottom` 直接 `setValue(maximum)`（`709–710`）→ 无读栏位 / 无粘底阈值 → 回读被打断 |
| 报错时整段异常文字像普通聊天内容贴出来 | 失败轮写 `system/note` 消息含异常链（`session_worker.py:746`）→ `set_data` 不分类（`664–667`）→ `MessageWidget` 同 `QLabel` 渲染（`501–507`）→ 无错误卡 / 无折叠 / 无修复动作 |
| 看不出哪条是助手、用的什么模型、跑到什么状态 | 助手分支透明卡片（`515`）+ 仅 9.5px 标签（`483`）→ 无头像 / 名称 / 模型 / 状态点 |
| 工具调用看不出用了什么工具、花了多久、改了什么 | 工具卡单文本框拼接四类输出（`598–609`）+ 裸毫秒（`575`）+ 仅显隐切换（`611–614`）→ 无分区、无 diff、无格式化耗时、无审批态 |

---

## 8. 待办核对项（进入重构前需补证据）

1. 在真实 Windows 11 桌面按 §2.7 矩阵采集三种中文输入法 + 英文键盘的事件序列与截图 / 录屏，确认 A-1 / A-3 / A-5 的实机表现。
2. 复核 `attach` 图标与各 chip 当前是否已有未连接的隐含后端能力（附件、工作目录、权限、模型、会话引用），形成"已实现 / 未实现"清单，供 P2 阶段决定渲染或隐藏（对应 D-5）。
3. 核对老会话 `messages` / `tool_calls` 表中现存 `kind` 取值分布，确认新增语义分类的映射覆盖度（本轮不做迁移，仅预留映射，详见 `REFACTOR-PLAN.md` §4）。
