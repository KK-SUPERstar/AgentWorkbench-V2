"""R1 事实证据：把 ctxA(py)/ctxC(ts) 的关键事实查询写成 JSON 报告。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
OUT = LAB / "logs" / "r1-facts.json"
env = dict(os.environ)
env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})

QUERIES = {
    "labels": "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt",
    "functions": "MATCH (f:Function) RETURN f.name AS name, f.file_path AS file, f.start_line AS line LIMIT 50",
    "classes": "MATCH (c:Class) RETURN c.name AS name, c.file_path AS file LIMIT 20",
    "files": "MATCH (f:File) RETURN f.name AS name, f.path AS path LIMIT 30",
    "rels": "MATCH ()-[r]->() RETURN type(r) AS rel, count(*) AS cnt",
    "calls": "MATCH (a)-[r:CALLS]->(b) RETURN a.name AS src, b.name AS dst LIMIT 50",
    "imports": "MATCH (a)-[r:IMPORTS]->(b) RETURN a.name AS src, b.name AS dst LIMIT 50",
}


def query(ctx: str, cypher: str):
    out = subprocess.run([CGD, "query", cypher, "--context", ctx],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=env, timeout=120, cwd=str(LAB))
    try:
        return json.loads(out.stdout[out.stdout.find("["):])
    except Exception:
        return {"error": (out.stdout or out.stderr)[-300:]}


report = {"lab": str(LAB), "contexts": {}}
for ctx, label in (("ctxA", "python"), ("ctxC", "typescript")):
    report["contexts"][ctx] = {"language": label}
    for key, cypher in QUERIES.items():
        report["contexts"][ctx][key] = query(ctx, cypher)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

for ctx, data in report["contexts"].items():
    print(f"== {ctx} ({data['language']}) ==")
    for key in ("labels", "functions", "classes", "rels", "calls", "imports"):
        value = data.get(key)
        if isinstance(value, list):
            print(f"  {key}: {len(value)} rows")
            for row in value[:6]:
                print("   ", json.dumps(row, ensure_ascii=False)[:150])
        else:
            print(f"  {key}: {json.dumps(value, ensure_ascii=False)[:200]}")
print("\nreport:", OUT)