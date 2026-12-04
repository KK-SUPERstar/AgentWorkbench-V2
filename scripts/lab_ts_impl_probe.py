"""查 CGC 语言解析器实现：TS/TSX 的 tree-sitter Query 与提取规则。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PKG = Path(os.path.join(os.environ["LOCALAPPDATA"], "AgentWorkbench", "tools", "cgc-venv",
                        "Lib", "site-packages", "codegraphcontext"))
hits = list(PKG.rglob("*.py"))
for path in hits:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        continue
    if "TypescriptTreeSitterParser" in text or "function_expression" in text:
        print("==", path.name)
        for i, line in enumerate(text.splitlines(), 1):
            if ("function_expression" in line or "method_definition" in line
                    or "class_definition" in line or "arrow_function" in line
                    or "QUERY" in line.upper() and "typescript" in line.lower()):
                print(f"{i}: {line.strip()[:150]}")