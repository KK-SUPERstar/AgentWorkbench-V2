"""R1：TS fixture 索引 + 事实查询（ctxC 已重建为文件路径）。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
env = dict(os.environ)
env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})


def run(args, label="", timeout=600):
    out = subprocess.run([CGD, *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=env,
                         timeout=timeout, cwd=str(LAB))
    print(f"--- {label} rc={out.returncode}")
    body = out.stdout or out.stderr
    start = body.find("[")
    print((body[start:start + 900] if start >= 0 else body[-500:])
          .encode("ascii", "replace").decode("ascii"))
    return out


print("== index ts_a into ctxC ==")
run(["index", str(LAB / "fixtures" / "fixture_ts_a"), "--context", "ctxC", "--force"],
    label="index-ts")

print("\n== ts facts ==")
for q in (
    "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt",
    "MATCH (f:Function) RETURN f.name AS name, f.file_path AS file LIMIT 20",
    "MATCH ()-[r]->() RETURN type(r) AS rel, count(*) AS cnt",
    "MATCH (a)-[r]->(b) RETURN labels(a) AS src, labels(b) AS dst, type(r) AS rel, a.name AS an, b.name AS bn LIMIT 20",
):
    run(["query", q, "--context", "ctxC"], label=f"ts:{q[:44]}")