"""R1：Function/Class 节点属性探针（源码定位字段名）。"""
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
        return {"error": (out.stdout or out.stderr)[-200:]}


print("== ctxA Function props ==")
print(json.dumps(query("ctxA", "MATCH (f:Function) RETURN f.name AS name, f.path AS path, f.start_line AS line, f.end_line AS end LIMIT 10"),
          ensure_ascii=False)[:900])
print("\n== ctxA Class props ==")
print(json.dumps(query("ctxA", "MATCH (c:Class) RETURN c.name AS name, c.path AS path LIMIT 5"),
          ensure_ascii=False)[:500])
print("\n== ctxA File props ==")
print(json.dumps(query("ctxA", "MATCH (f:File) RETURN f.name AS name, f.path AS path, f.content_hash AS hash LIMIT 5"),
          ensure_ascii=False)[:600])