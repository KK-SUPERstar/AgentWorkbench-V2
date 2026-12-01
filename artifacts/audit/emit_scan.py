import ast
import json
from pathlib import Path

ROOT = Path(r"G:\AgentWorkbench\src\agent_workbench")
SPECIAL = {"agent_workbench.runtime.events.EventBus.emit"}  # definition site


def qualname_stack(node):
    return ""


records = []
dynamic = []
for path in sorted(ROOT.rglob("*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    rel = path.relative_to(ROOT).as_posix()
    parents = {}

    class V(ast.NodeVisitor):
        def __init__(self):
            self.func = []

        def visit_FunctionDef(self, node):
            self.func.append(node.name)
            self.generic_visit(node)
            self.func.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            f = node.func
            name = None
            if isinstance(f, ast.Attribute):
                name = f.attr
            elif isinstance(f, ast.Name):
                name = f.id
            if name == "emit" and node.args:
                arg = node.args[0]
                caller = ".".join(self.func) or "<module>"
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    records.append((rel, caller, node.lineno, arg.value))
                else:
                    dynamic.append((rel, caller, node.lineno, ast.unparse(arg)[:60]))
            self.generic_visit(node)

    V().visit(tree)

kinds = sorted({r[3] for r in records})
out = {
    "total_sites": len(records),
    "kinds": kinds,
    "kind_count": len(kinds),
    "sites": records,
    "dynamic": dynamic,
}
Path(r"G:\AgentWorkbench\artifacts\audit\emit_sites.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("kinds", len(kinds), "sites", len(records), "dynamic", len(dynamic))
for k in kinds:
    n = sum(1 for r in records if r[3] == k)
    print(f"  {k}: {n}")
print("dynamic:", dynamic[:10])
