from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(r"G:\AgentWorkbench\src\agent_workbench")
FILES = [
    "application/service.py",
    "application/memory_policy.py",
    "application/session_deletion.py",
    "application/codex_accounts.py",
    "runtime/manager.py",
    "runtime/session_worker.py",
    "runtime/supervisor.py",
    "runtime/events.py",
    "runtime/budget.py",
    "runtime/guard.py",
    "runtime/signal_hub.py",
    "runtime/subscriptions.py",
    "runtime/side_effects.py",
    "runtime/execution_recorder.py",
    "runtime/memory.py",
    "runtime/agent_builder.py",
    "runtime/conversation.py",
    "messaging/bus.py",
    "adapters/base.py",
    "adapters/registry.py",
    "storage/repositories.py",
    "storage/event_log.py",
    "api/events.py",
    "api/deps.py",
    "api/app.py",
]

for rel in FILES:
    path = SRC / rel
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    tree = ast.parse(text)
    print(f"\n### {rel}  ({text.count(chr(10)) + 1} lines)")
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases) or "-"
            methods = [
                f"{n.name}({', '.join(a.arg for a in n.args.args if a.arg != 'self')})@{n.lineno}"
                for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            print(f"class {node.name}({bases}) @{node.lineno}  methods={len(methods)}")
            print("   " + "; ".join(methods))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = ", ".join(a.arg for a in node.args.args)
            print(f"def {node.name}({args}) @{node.lineno}")
