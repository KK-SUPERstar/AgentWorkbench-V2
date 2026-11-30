import asyncio, os, subprocess, sys, time, shutil
from pathlib import Path

REPO = Path(r"G:\AgentWorkbench")
sys.path.insert(0, str(REPO / "scripts"))
import acceptance_ui_s7b3_markdown as s

root = REPO / "artifacts" / "migration" / "s7e" / "s7d_root"
if root.exists():
    shutil.rmtree(root, ignore_errors=True)
for n in ("data", "logs", "runtime", "workspace"):
    (root / n).mkdir(parents=True, exist_ok=True)
asyncio.run(s.seed(root))
EXE = REPO / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"
env = dict(os.environ)
env["AW_BASE_DIR"] = str(root)
env["AW_REPO_ROOT"] = str(REPO)
env["AW_TRAY"] = "0"
env["AGENT_WORKBENCH_DATA_DIR"] = str(root)
env.pop("AW_SESSION_WINDOWS", None)
p = subprocess.Popen([str(EXE), "--probe=window"], cwd=str(EXE.parent), env=env)
for i in range(40):
    time.sleep(2)
    files = sorted(x.name for x in (root / "runtime").glob("*"))
    print(i, p.poll(), files, flush=True)
    if p.poll() is not None:
        break
    if (root / "runtime" / "ui_probe.json").exists():
        print((root / "runtime" / "ui_probe.json").read_text(encoding="utf-8"), flush=True)
        break
if p.poll() is None:
    p.kill()
print("logs:", sorted(x.name for x in (root / "logs").glob("*")))
