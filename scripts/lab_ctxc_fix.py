"""删除旧 ctxC 注册并重建（实验根内）。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()


def run(args, label=""):
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    out = subprocess.run(
        [CGD, *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, timeout=120, cwd=str(LAB),
    )
    print(f"--- {label} rc={out.returncode}")
    print((out.stdout or out.stderr)[-400:].encode("ascii", "replace").decode("ascii"))


run(["context", "delete", "ctxC"], label="delete ctxC")
run(["context", "create", "ctxC", "--database", "kuzudb",
     "--db-path", str(LAB / "stores" / "ctxc.db")], label="create ctxC")
run(["context", "list"], label="list")