import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
env = {
    "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    "PATH": os.environ.get("PATH", ""),
    "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
    "USERPROFILE": os.environ.get("USERPROFILE", ""),
    "APPDATA": os.environ.get("APPDATA", ""),
    "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
}
ctx = "aw_w_py_gen_py_a"
for prop in ("start_line", "line_number", "end_line"):
    out = subprocess.run([CGD, "query",
                          f"MATCH (f:Function) RETURN f.name AS name, f.{prop} AS x LIMIT 3",
                          "--context", ctx],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=env, timeout=60, cwd=str(LAB))
    ok = out.returncode == 0
    print(f"{prop}: rc={out.returncode} ok={ok}")
    if not ok:
        print("  err:", (out.stdout or out.stderr)[-200:])
    else:
        print("  ", (out.stdout or "")[-200:])