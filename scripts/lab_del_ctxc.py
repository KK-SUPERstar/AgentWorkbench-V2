import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
env = dict(os.environ)
env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})

proc = subprocess.run([CGD, "context", "delete", "ctxC"], input="y\n",
                      capture_output=True, text=True, encoding="utf-8",
                      errors="replace", env=env, timeout=120, cwd=str(LAB))
print("delete rc:", proc.returncode)
print("stdout:", (proc.stdout or "")[-400:])

out = subprocess.run([CGD, "context", "create", "ctxC", "--database", "kuzudb",
                      "--db-path", str(LAB / "stores" / "ctxc.db")],
                     capture_output=True, text=True, encoding="utf-8",
                     errors="replace", env=env, timeout=120, cwd=str(LAB))
print("create rc:", out.returncode)
print("stdout:", (out.stdout or "")[-300:])