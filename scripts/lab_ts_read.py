"""读 CGC typescript.py 的 Query 定义（前 80 行）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PKG = Path(os.path.join(os.environ["LOCALAPPDATA"], "AgentWorkbench", "tools", "cgc-venv",
                        "Lib", "site-packages", "codegraphcontext"))
path = next(p for p in PKG.rglob("*.py") if p.name == "typescript.py")
text = path.read_text(encoding="utf-8", errors="replace")
lines = text.splitlines()
for i, line in enumerate(lines[:90], 1):
    print(f"{i}: {line[:150]}")