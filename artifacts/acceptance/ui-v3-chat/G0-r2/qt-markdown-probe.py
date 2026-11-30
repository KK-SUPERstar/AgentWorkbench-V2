import os, sys, re
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import qVersion
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QApplication, QTextBrowser

app = QApplication(sys.argv)
print("Qt runtime:", qVersion())

md = """# H1 一级标题
## H2 二级
### H3 三级
#### H4 四级
##### H5 五级
###### H6 六级

**粗体文字** 与 *斜体文字* 与 `inline_code` 行内代码。

- 无序 A
  - 嵌套 A1
  - 嵌套 A2
- 无序 B

1. 有序一
2. 有序二

> 这是一段引用块，引用内容。

```python
def hello(name: str) -> None:
    print("Hello", name)
```

| 功能 | 支持 |
|---|---|
| 表格 | 待测 |
| 代码 | 待测 |

[超链接文字](https://example.com)

![图片占位](https://example.com/a.png)

---
"""

doc = QTextDocument()
doc.setMarkdown(md)
html = doc.toHtml()

checks = {
    "H1 (<h1>)": "<h1" in html.lower(),
    "H2 (<h2>)": "<h2" in html.lower(),
    "H3 (<h3>)": "<h3" in html.lower(),
    "粗体 <b>/<strong>": ("<b>" in html.lower()) or ("<strong>" in html.lower()),
    "斜体 <em>/<i>": ("<em>" in html.lower()) or ("<i>" in html.lower()),
    "行内代码 <code>": "<code" in html.lower(),
    "无序列表 <ul>": "<ul>" in html.lower(),
    "有序列表 <ol>": "<ol>" in html.lower(),
    "嵌套列表": html.lower().count("<ul>") >= 2,
    "引用块 <blockquote>": "<blockquote" in html.lower(),
    "代码块 <pre>": "<pre" in html.lower(),
    "Markdown 表格 <table>": "<table" in html.lower(),
    "超链接 <a>": "<a " in html.lower(),
    "分隔线 <hr>": "<hr" in html.lower(),
}
for k, v in checks.items():
    print(f"{('PASS' if v else 'FAIL')}  {k}")

out = r"G:\AgentWorkbench\artifacts\acceptance\ui-v3-chat\G0-r2\qt-markdown-dump.html"
open(out, "w", encoding="utf-8").write(html)
print("HTML chars:", len(html), "->", out)
import re as _re
for tag in ["b>", "strong>", "em>", "i>", "code", "ul", "ol", "li", "blockquote", "table", "th", "td", "hr", "a ", "h1", "h2", "h3", "h4", "h5", "h6", "img", "pre", "monospace", "font-weight", "font-style"]:
    print(f"{tag:14s} {html.lower().count(tag)}")

# QTextBrowser 是否有 setMarkdown
tb = QTextBrowser()
print("QTextBrowser.setMarkdown:", hasattr(tb, "setMarkdown"))

# Pygments 是否可导入
try:
    import pygments
    print("Pygments installed:", pygments.__version__)
except Exception as e:
    print("Pygments not importable:", e)
