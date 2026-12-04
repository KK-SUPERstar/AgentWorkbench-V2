"""修正版：tree-sitter 0.21.3 set_language + dump TS 节点类型。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = Path(r"G:\AW-MERGE\scripts\lab_ts_sample.ts")

from tree_sitter import Parser
from tree_sitter_languages import get_language

for lang in ("python", "typescript", "tsx"):
    print(f"== {lang} ==")
    try:
        parser = Parser()
        parser.set_language(get_language(lang))
        tree = parser.parse(str(TS).encode("utf-8") if lang != "python" else str(TS).encode("utf-8"))
        root = tree.root_node
        types = set()

        def walk(node):
            types.add(node.type)
            for i in range(node.child_count):
                c = node.child(i) if hasattr(node, "child") else node.children[i]
                if c is not None:
                    walk(c)

        walk(root)
        relevant = sorted(t for t in types if any(
            k in t for k in ("function", "method", "class", "arrow", "declaration")))
        print("relevant:", relevant)
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")