"""R1：Function 节点完整属性（探针）。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
env = dict(os.environ)
env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})


def query(ctx: str, cypher: str):
    out = subprocess.run([CGD, "query", cypher, "--context", ctx],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", env=env, timeout=120, cwd=str(LAB))
    try:
        return json.loads(out.stdout[out.stdout.find("["):])
    except Exception:
        return {"error": (out.stdout or out.stderr)[-300:]}


print("== Function raw ==")
print(json.dumps(query("ctxA", "MATCH (f:Function) RETURN f LIMIT 3"), ensure_ascii=False)[:1500])
print("\n== File raw ==")
print(json.dumps(query("ctxA", "MATCH (f:File) RETURN f LIMIT 2"), ensure_ascii=False)[:800])