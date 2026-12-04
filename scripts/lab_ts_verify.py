"""验证 CGC TS 解析（grammar 已离线就位）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LAB = Path(sys.argv[1]).resolve()
TS = LAB / "fixtures" / "fixture_ts_a"

from codegraphcontext.tools.tree_sitter_parser import TreeSitterParser

for lang in ("python", "typescript"):
    parser = TreeSitterParser(lang)
    if lang == "python":
        fixture = LAB / "fixtures" / "fixture_py_a"
        target = fixture / "app.py"
    else:
        fixture = TS
        target = fixture / "src" / "gateway.ts"
    out = parser.parse(target)
    print(f"== {lang} ==")
    if isinstance(out, dict) and out.get("error"):
        print("ERROR:", out["error"])
    else:
        print("functions:", len(out.get("functions") or []))
        for f in (out.get("functions") or [])[:6]:
            print("  ", f.get("name"), f.get("line_number"), f.get("class_context"))
        print("classes:", len(out.get("classes") or []))
        for c in (out.get("classes") or [])[:4]:
            print("  ", c.get("name"))