"""dump 已装 grammar 的实际 AST 节点类型（TS/TSX）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = Path(r"G:\AW-MERGE\scripts\lab_ts_sample.ts")
TS.write_text(
    'export function entryPoint() {\n'
    '  return routeTo("api");\n'
    '}\n'
    'const fn = (a: string) => a;\n'
    'class Gateway {\n'
    '  constructor() {}\n'
    '  run() { return entryPoint(); }\n'
    '}\n',
    encoding="utf-8",
)

from tree_sitter import Parser
from tree_sitter_languages import get_language

for lang in ("typescript", "tsx"):
    print(f"== {lang} ==")
    try:
        parser = Parser(get_language(lang))
        tree = parser.parse(str(TS).encode("utf-8"))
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
            k in t for k in ("function", "method", "class", "arrow", "declaration", "expression")))
        print("relevant node types:", relevant)
        print("all count:", len(types))
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")