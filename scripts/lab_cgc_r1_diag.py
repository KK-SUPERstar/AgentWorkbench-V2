"""R1 诊断：逐段取证索引管线（discover/parse/extract/write/readback）。

只读实验根；不触碰用户全局 DB。捕获 stdout/stderr/异常，不吞异常。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
CTX = "ctxA"


def run(args, timeout=600, label=""):
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    out = subprocess.run(
        [CGD, *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, timeout=timeout, cwd=str(LAB),
    )
    print(f"--- {label} rc={out.returncode}")
    if out.stdout:
        print("STDOUT:", out.stdout[-1500:].encode("ascii", "replace").decode("ascii"))
    if out.stderr:
        print("STDERR:", out.stderr[-1200:].encode("ascii", "replace").decode("ascii"))
    return out


def main() -> int:
    print("== db files in lab stores ==")
    for p in sorted((LAB / "stores").rglob("*")):
        if p.is_file():
            print(p, p.stat().st_size)

    print("\n== full index (capture everything) ==")
    out = run(["index", str(LAB / "fixtures" / "fixture_py_a"), "--context", CTX, "--force"],
              label="index")

    print("\n== list (indexed repos in ctxA) ==")
    run(["list", "--context", CTX], label="list")

    print("\n== Repository node properties ==")
    run(["query", "MATCH (r:Repository) RETURN r", "--context", CTX], label="repo-props")

    print("\n== all labels ==")
    run(["query", "MATCH (n) RETURN DISTINCT labels(n) AS label", "--context", CTX],
        label="labels")

    print("\n== stats ==")
    run(["stats", "--context", CTX], label="stats")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())