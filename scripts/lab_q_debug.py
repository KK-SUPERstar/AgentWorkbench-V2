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
for ctx in ("aw_w_py_gen_py_a", "aw_w_ts_gen_ts_a"):
    out = subprocess.run([CGD, "query",
                          "MATCH (f:File) RETURN f.name AS name, f.relative_path AS relative_path, f.path AS path LIMIT 100",
                          "--context", ctx],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=env, timeout=60, cwd=str(LAB))
    print(f"== {ctx} rc={out.returncode}")
    print("STDOUT:", (out.stdout or "")[-600:])
    print("STDERR:", (out.stderr or "")[-400:])