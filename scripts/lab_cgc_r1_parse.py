"""R1 parse 阶段（纯）：TreeSitterParser('python').parse(file) 捕获异常。"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FIXTURE = Path(sys.argv[1]).resolve()

print("== TreeSitterParser('python') ==")
try:
    from codegraphcontext.tools.tree_sitter_parser import TreeSitterParser

    parser = TreeSitterParser("python")
    print("parser ok")
except Exception:
    traceback.print_exc()
    raise SystemExit(1)

for name in ("app.py", "helpers.py"):
    path = FIXTURE / name
    print(f"\n== parse {name} ==")
    try:
        result = parser.parse(path)
        print("result type:", type(result))
        print("result:", str(result)[:400])
    except Exception:
        print("EXCEPTION:")
        traceback.print_exc()

print("\n== TreeSitterParser('typescript') ==")
try:
    ts = TreeSitterParser("typescript")
    print("ts parser ok")
    root = FIXTURE.parent / "fixture_ts_a"
    print("parse gateway.ts:")
    try:
        result = ts.parse(root / "src" / "gateway.ts")
        print("result type:", type(result))
        print("result:", str(result)[:300])
    except Exception:
        traceback.print_exc()
except Exception:
    traceback.print_exc()