"""R1 深挖：为什么 repo 注册了但 File=0？直接查 Kuzu 全节点 + 索引完整输出。"""
from __future__ import annotations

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
        print("STDOUT:", out.stdout[-2500:].encode("ascii", "replace").decode("ascii"))
    if out.stderr:
        print("STDERR:", out.stderr[-800:].encode("ascii", "replace").decode("ascii"))
    return out


def main() -> int:
    print("== ALL nodes (any label) ==")
    run(["query", "MATCH (n) RETURN labels(n) AS label, n.name AS name, n.path AS path, n.file_path AS fp LIMIT 50",
        "--context", CTX], label="all-nodes")

    print("\n== rels count ==")
    run(["query", "MATCH ()-[r]->() RETURN count(r) AS rels", "--context", CTX], label="rels")

    print("\n== index with --summarize (full stdout) ==")
    run(["index", str(LAB / "fixtures" / "fixture_py_a"), "--context", CTX, "--force", "--summarize"],
        label="index-summarize")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())