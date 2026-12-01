from __future__ import annotations

import ast
import json
from collections import defaultdict
from pathlib import Path

SRC = Path(r"G:\AgentWorkbench\src\agent_workbench")
names: dict[tuple[str, str], list[str]] = defaultdict(list)

for path in SRC.rglob("*.py"):
    if "__pycache__" in path.parts:
        continue
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="replace"))
    except SyntaxError:
        continue
    rel = str(path.relative_to(SRC))
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names[("method", sub.name)].append(f"{rel}:{node.name}.{sub.name}@{sub.lineno}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names[("func", node.name)].append(f"{rel}:{node.name}@{node.lineno}")

dups = {f"{k[0]}:{k[1]}": v for k, v in names.items() if len(v) > 1 and not k[1].startswith("__")}
print(len(dups), "duplicated definition names")
for name, locs in sorted(dups.items(), key=lambda kv: -len(kv[1])):
    if name.split(":")[1] in {"close", "start", "stop", "list", "get", "add", "set", "run", "shutdown", "_on_event", "read", "write", "delete", "create", "update"}:
        continue
    print(f"{name}  x{len(locs)}")
    for loc in locs:
        print("   ", loc)
Path(r"G:\AgentWorkbench\artifacts\audit\duplicates.json").write_text(
    json.dumps(dups, ensure_ascii=False, indent=2), encoding="utf-8"
)
