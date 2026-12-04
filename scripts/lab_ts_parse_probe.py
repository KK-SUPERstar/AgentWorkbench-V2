"""TS/TSX 解析链路调查：
1. grammar 是否加载（tree_sitter_languages 0.21.3 下）
2. CGC 提取规则用的 tree-sitter Query 是否匹配 TS AST
3. TS/TSX 扩展名映射
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LAB = Path(sys.argv[1]).resolve()
TS = LAB / "fixtures" / "fixture_ts_a"

print("== 1. grammar load ==")
try:
    from tree_sitter_languages import get_language

    for lang in ("typescript", "tsx"):
        try:
            l = get_language(lang)
            print(f"get_language('{lang}'): OK {l}")
        except Exception as exc:
            print(f"get_language('{lang}'): {type(exc).__name__}: {exc}")
except Exception:
    traceback.print_exc()

print("\n== 2. CGC TreeSitterParser('typescript') on gateway.ts ==")
try:
    from codegraphcontext.tools.tree_sitter_parser import TreeSitterParser

    parser = TreeSitterParser("typescript")
    out = parser.parse(TS / "src" / "gateway.ts")
    print("type:", type(out))
    if isinstance(out, dict):
        print("keys:", list(out)[:15])
        if "error" in out:
            print("ERROR:", out["error"])
        else:
            print("functions:", len(out.get("functions") or []))
            for f in (out.get("functions") or [])[:5]:
                print("  ", f.get("name"), f.get("line_number"))
except Exception:
    traceback.print_exc()

print("\n== 3. raw AST (function_expression / method_definition) ==")
try:
    from tree_sitter import Parser

    from tree_sitter_languages import get_language

    p = Parser(get_language("typescript"))
    tree = p.parse(str(TS / "src" / "gateway.ts").encode())
    root = tree.root_node

    def walk(node, depth=0):
        if depth > 6:
            return
        print("  " * depth + f"{node.type}: {node.text[:40]!r}")
        for i in range(node.child_count):
            walk(node.children[i] or node.child(i), depth + 1)

    walk(root)
except Exception:
    traceback.print_exc()