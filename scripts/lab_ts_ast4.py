"""打印全部节点类型（判断 grammar 是否真的在解析）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = Path(r"G:\AW-MERGE\scripts\lab_ts_sample.ts")
PY = Path(r"G:\AW-MERGE\scripts\lab_py_sample.py")

from tree_sitter import Parser
from tree_sitter_languages import get_language

for lang, fixture in (("python", PY), ("typescript", TS)):
    print(f"== {lang} ==")
    parser = Parser()
    parser.set_language(get_language(lang))
    tree = parser.parse(str(fixture).encode("utf-8"))
    root = tree.root_node
    types = {}
    stack = [root]
    while stack:
        node = stack.pop()
        types[node.type] = types.get(node.type, 0) + 1
        stack.extend(node.children)
    for name, cnt in sorted(types.items()):
        print(f"  {name}: {cnt}")