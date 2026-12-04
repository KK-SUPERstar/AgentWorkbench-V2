"""查 CGC TS 提取规则：tree-sitter Query 定义的节点类型 vs grammar 实际产出。"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from codegraphcontext.tools import tree_sitter_parser as tsp

src = inspect.getsource(tsp)
lines = src.splitlines()
print("== query definitions in tree_sitter_parser.py ==")
for i, line in enumerate(lines, 1):
    if "QUERY" in line or "query" in line and ("function" in line.lower() or "method" in line.lower() or "class" in line.lower()):
        print(f"{i}: {line[:140]}")

print("\n== language-specific query map ==")
for i, line in enumerate(lines, 1):
    if "typescript" in line.lower() or "tsx" in line.lower():
        print(f"{i}: {line[:140]}")