这个需求我建议直接升级为 **ChatGPT 风格的专业 AI 对话界面**，而不是简单调整字体和按钮。

我重新检查了 `AgentWorkbench` 的 `components.py`，发现目前已经有消息组件和复制功能，但渲染方式比较基础。

## **一、目前源码存在的问题**

文件：`src/agent_workbench/ui/components.py`

当前 `MessageWidget` 使用：

```
body = QLabel(text)body.setWordWrap(True)body.setTextInteractionFlags(    Qt.TextInteractionFlag.TextSelectableByMouse)
```

这意味着：

- Markdown 标题不会真正形成标题层级。
- 列表、表格、引用无法按标准 Markdown 结构呈现。
- 代码块缺乏独立的代码容器。
- 行间距、段落间距不够合理。
- 长篇技术回答阅读体验较差。

另外，源码第491–499行实际上已经存在复制按钮。

```
copy = QToolButton()copy.setText("复制")copy.clicked.connect(lambda: self._copy(text))
```

所以不需要重新发明复制功能，而是应该升级现有组件。

源码：[components.py](https://github.com/KK-SUPERstar/AgentWorkbench/blob/main/src/agent_workbench/ui/components.py?utm_source=chatgpt.com)

## **二、建议采用的 ChatGPT 风格**

**助手**

刚刚

# **项目技术分析报告**

**一、核心问题**

当前系统存在三个需要优化的技术环节：

1. 消息结构化渲染
2. 代码块与表格展示
3. 长文本阅读体验

**二、技术方案**

采用 Markdown 渲染引擎，将模型输出转换为富文本结构。

**Python 示例**

Python

```
def hello():    print("Hello Agent")
```

**三、技术对比**

| **功能**   | **升级目标** |
| -------- | -------- |
| Markdown | 完整结构化    |
| 代码块      | 独立展示     |
| 复制       | 一键复制全文   |

&#x20;已完成

复制回答

界面效果示意，重点是纯黑正文、清晰层级和独立代码区域。

## **三、具体技术改造**

| 模块       | 技术实现                      |
| -------- | ------------------------- |
| Markdown | QTextDocument Markdown 渲染 |
| 消息容器     | QTextBrowser / 自定义富文本组件   |
| 标题       | H1–H6 层级                  |
| 列表       | 有序、无序列表                   |
| 表格       | Markdown 表格               |
| 代码块      | 独立代码容器、语法高亮               |
| 引用       | 左侧边框引用样式                  |
| 数学公式     | 后续扩展 LaTeX 渲染             |
| 复制       | QClipboard                |
| 超链接      | 可点击外部链接                   |

建议利用 PySide6 / Qt 自带的 Markdown 能力，先不增加额外依赖。复杂数学公式可以作为后续独立模块。

## **四、字体和颜色规范**

我建议明确规定：

- 助手正文：`#000000`，纯黑。
- 助手回答背景：`#FFFFFF`，纯白。
- 一级标题：纯黑、加粗。
- 二级标题：纯黑、加粗。
- 正文：14–15px。
- 行高：1.65–1.8。
- 段落间距：12–16px。
- 代码背景：`#F1F3F5`。
- 代码字体：Cascadia Code / Consolas。
- 表格边框：浅灰色。
- 引用区域：浅灰背景。

这里有一个关键设计决定：即使整个工作台采用暗色主题，助手回答区域仍然保持白底黑字，不能让全局暗色主题覆盖正文颜色。

## **五、复制功能升级**

建议每条助手消息底部统一提供：

复制

有帮助

重新生成

其中复制必须满足：

1. 复制完整回答，而不是屏幕上选中的部分。
2. Markdown 表格、代码块、列表保留原始 Markdown 格式。
3. 不复制消息时间、助手名称、工具卡片。
4. 点击后提示「已复制」。
5. 流式生成尚未完成时，可以复制当前已经生成的内容。

## **六、交给开发 Agent 的实施要求**

# AgentWorkbench：对话渲染系统升级

基于当前 GitHub main 分支源码实施，不要重写整个 UI。

## 1. 核心目标

将现有 QLabel 纯文本消息展示升级为 ChatGPT 风格的 Markdown 结构化输出界面。

## 2. 修改文件

重点修改：

- src/agent_workbench/ui/components.py
- src/agent_workbench/ui/design.py
- 必要时修改 main_window_v2.py、focus_window_v2.py

## 3. Markdown 渲染

将 MessageWidget 中的 QLabel(text) 替换为支持 Markdown 的富文本组件。

必须支持：

- H1-H6 标题
- 粗体、斜体、行内代码
- 有序和无序列表
- Markdown 表格
- 引用块
- 代码块
- 超链接
- 分隔线

保留原始 Markdown 字符串，渲染结果与复制内容分离。

## 4. 视觉规范

助手回答区域：

- 背景不用改
- 正文纯黑 #000000
- 标题纯黑
- 正文 14-15px
- 行高 1.65-1.8
- 合理的段落间距
- 代码块使用浅灰色背景
- 代码使用等宽字体
- 表格具备边框、表头和合理内边距

正文颜色必须不受工作台深色主题影响。

## 5. 复制功能

升级现有 MessageWidget 复制按钮：

- 复制完整助手回答。
- 保留 Markdown 原始格式。
- 不包含消息元数据、工具调用卡片。
- 复制成功显示反馈。
- 支持复制流式生成中的当前内容。

不要重复创建已经存在的复制功能。

## 6. 流式输出

- 流式输出期间保持 Markdown 渲染能力。
- 避免每个 token 都重新创建整个消息组件。
- 消息完成后正确刷新最终格式。
- 不影响现有消息顺序、滚动定位和工具调用卡片。
- 主工作台和 FocusWindow 必须共用同一套渲染组件。

## 7. 验收

使用真实测试文本验证：

- 长篇技术报告
- 多级标题
- 嵌套列表
- Markdown 表格
- 多语言代码块
- 超长代码
- 引用和链接
- 中文与英文混排
- 流式生成中复制
- 深色工作台下白底黑字

运行 pytest 和项目构建检查，不能破坏现有 A2A 协作、工具调用和消息持久化。

提交修改文件清单、实现说明和测试结果。不得只做视觉模拟。

**我的建议：** 这次把消息渲染抽象成统一的 `MessageRenderer`，主窗口和独立窗口共用。以后再加入图片、文件预览、公式、执行结果卡片，也不用重新改造整个对话系统。