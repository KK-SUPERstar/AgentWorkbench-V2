"""Static inventory of the AgentWorkbench backend (read-only).

Emits: module sizes, top-level defs/classes, internal import edges, layer edges,
and intra-layer dependency cycles (SCCs).
"""

from __future__ import annotations

import ast
import json
from collections import defaultdict
from pathlib import Path

SRC = Path(r"G:\AgentWorkbench\src\agent_workbench")
OUT = Path(r"G:\AgentWorkbench\artifacts\audit")
OUT.mkdir(parents=True, exist_ok=True)

LAYERS = ("api", "application", "runtime", "storage", "adapters", "providers", "tools", "messaging", "domain", "security", "utils")


def module_name(path: Path) -> str:
    rel = path.relative_to(SRC).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(["agent_workbench"] + parts) if parts else "agent_workbench"


modules: dict[str, dict] = {}
edges: dict[str, set[str]] = defaultdict(set)

for path in sorted(SRC.rglob("*.py")):
    if "__pycache__" in path.parts:
        continue
    name = module_name(path)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    tree = ast.parse(text)
    classes = []
    funcs = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            classes.append({"name": node.name, "line": node.lineno, "methods": methods})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs.append({"name": node.name, "line": node.lineno, "async": isinstance(node, ast.AsyncFunctionDef)})
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("agent_workbench"):
            imports.append(node.module)
            edges[name].add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("agent_workbench"):
                    imports.append(alias.name)
                    edges[name].add(alias.name)
    modules[name] = {
        "path": str(path.relative_to(SRC.parent.parent)),
        "lines": text.count("\n") + 1,
        "classes": classes,
        "functions": funcs,
        "imports": sorted(set(imports)),
        "layer": name.split(".")[1] if len(name.split(".")) > 1 else "root",
    }

# resolve edges to known modules (prefix match on longest module)
known = sorted(modules, key=len, reverse=True)
resolved: dict[str, set[str]] = {}
for src, targets in edges.items():
    out = set()
    for t in targets:
        for k in known:
            if t == k or t.startswith(k + "."):
                out.add(k)
                break
    resolved[src] = out

# Tarjan SCC
index = 0
stack: list[str] = []
on_stack: set[str] = set()
indices: dict[str, int] = {}
low: dict[str, int] = {}
sccs: list[list[str]] = []


def strongconnect(v: str) -> None:
    global index
    indices[v] = low[v] = index
    index += 1
    stack.append(v)
    on_stack.add(v)
    for w in resolved.get(v, ()):  # type: ignore[arg-type]
        if w not in indices:
            strongconnect(w)
            low[v] = min(low[v], low[w])
        elif w in on_stack:
            low[v] = min(low[v], indices[w])
    if low[v] == indices[v]:
        comp = []
        while True:
            w = stack.pop()
            on_stack.discard(w)
            comp.append(w)
            if w == v:
                break
        if len(comp) > 1:
            sccs.append(sorted(comp))


for m in sorted(resolved):
    if m not in indices:
        strongconnect(m)

layer_edges = defaultdict(set)
for src, targets in resolved.items():
    sl = modules[src]["layer"]
    for t in targets:
        tl = modules[t]["layer"]
        if sl != tl:
            layer_edges[f"{sl}->{tl}"].add(f"{src} => {t}")

payload = {
    "module_count": len(modules),
    "total_lines": sum(m["lines"] for m in modules.values()),
    "modules": modules,
    "edges": {k: sorted(v) for k, v in resolved.items()},
    "cycles": sccs,
    "layer_edges": {k: sorted(v) for k, v in sorted(layer_edges.items())},
}
(OUT / "inventory.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

print("modules", len(modules), "lines", payload["total_lines"])
print("cycles:", len(sccs))
for c in sccs:
    print("  CYCLE", " <-> ".join(c))
print("layer edges:")
for k, v in sorted(layer_edges.items()):
    print(f"  {k}: {len(v)}")
