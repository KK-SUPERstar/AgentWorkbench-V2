import ast
from pathlib import Path

SRC = Path(r"G:\AgentWorkbench\src\agent_workbench")
rows = []
for p in SRC.rglob("*.py"):
    if "__pycache__" in p.parts:
        continue
    tree = ast.parse(p.read_text(encoding="utf-8-sig", errors="replace"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and hasattr(node, "end_lineno"):
            span = node.end_lineno - node.lineno + 1
            if span >= 60:
                rows.append((span, str(p.relative_to(SRC)), node.name, node.lineno))
rows.sort(reverse=True)
for span, path, name, line in rows[:18]:
    print(f"{span:4d}  {path}:{line}  {name}")
print("total functions>=60 lines:", len(rows))
