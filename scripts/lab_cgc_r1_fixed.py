"""R1：经验证依赖组合（tree-sitter 0.21.3 + tree_sitter_languages 1.10.2）
索引 fixture 并查询真实事实。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()


def run(args, timeout=600, label=""):
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    out = subprocess.run(
        [CGD, *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, timeout=timeout, cwd=str(LAB),
    )
    print(f"--- {label} rc={out.returncode}")
    if out.stdout:
        print("STDOUT:", out.stdout[-1200:].encode("ascii", "replace").decode("ascii"))
    if out.stderr:
        print("STDERR:", out.stderr[-600:].encode("ascii", "replace").decode("ascii"))
    return out


def main() -> int:
    run(["context", "create", "ctxC", "--database", "kuzudb",
         "--db-path", str(LAB / "stores" / "ctxc.db")], label="create ctxC")

    print("\n== index py_a into ctxA ==")
    run(["index", str(LAB / "fixtures" / "fixture_py_a"), "--context", "ctxA", "--force"],
        label="index-py")

    print("\n== index ts_a into ctxC ==")
    run(["index", str(LAB / "fixtures" / "fixture_ts_a"), "--context", "ctxC", "--force"],
        label="index-ts")

    time.sleep(2)

    print("\n== query ctxA facts ==")
    for q in (
        "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt",
        "MATCH (f:Function) RETURN f.name AS name, f.file_path AS file LIMIT 20",
        "MATCH (c:Class) RETURN c.name AS name, c.file_path AS file LIMIT 10",
        "MATCH ()-[r]->() RETURN type(r) AS rel, count(*) AS cnt",
        "MATCH (a)-[r:CALLS]->(b) RETURN a.name AS src, b.name AS dst LIMIT 20",
    ):
        out = run(["query", q, "--context", "ctxA"], label=f"q:{q[:40]}")
        body = out.stdout
        start = body.find("[")
        print((body[start:start + 800] if start >= 0 else body[:300]))

    print("\n== query ctxC (ts) facts ==")
    for q in (
        "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt",
        "MATCH (f:Function) RETURN f.name AS name, f.file_path AS file LIMIT 20",
    ):
        out = run(["query", q, "--context", "ctxC"], label=f"ts:{q[:40]}")
        body = out.stdout
        start = body.find("[")
        print((body[start:start + 600] if start >= 0 else body[:300]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())