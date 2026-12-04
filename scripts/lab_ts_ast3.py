"""dump TS AST（0.21.3 children API）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = Path(r"G:\AW-MERGE\scripts\lab_ts_sample.ts")
PY = Path(r"G:\AW-MERGE\scripts\lab_py_sample.py")
PY.write_text("def handler_a():\n    helper_b('x')\n\nclass Svc:\n    def run(self):\n        handler_a()\n",
              encoding="utf-8")

from tree_sitter import Parser
from tree_sitter_languages import get_language

for lang, fixture in (("python", PY), ("typescript", TS), ("tsx", TS)):
    print(f"== {lang} ==")
    parser = Parser()
    parser.set_language(get_language(lang))
    tree = parser.parse(str(fixture).encode("utf-8"))
    root = tree.root_node
    types = set()

    stack = [root]
    while stack:
        node = stack.pop()
        types.add(node.type)
        stack.extend(node.children)
    relevant = sorted(t for t in types if any(
        k in t for k in ("function", "method", "class", "arrow", "declaration")))
    print("relevant:", relevant[:30])
    print("total types:", len(types))