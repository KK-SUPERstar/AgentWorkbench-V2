import asyncio
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_workbench.codegraph.cgc_worker import (
    CgcWorker, QUERY_FILES, QUERY_FUNCTIONS, QUERY_CALLS,
)
from agent_workbench.codegraph.contracts import IndexGenerationSpec

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")
LAB = Path(os.environ["AW_CG_LAB"]).resolve()


async def main():
    worker = CgcWorker(executable=CGD, data_root=LAB)
    spec = IndexGenerationSpec(
        workspace_id="w_dbg", generation_id="gen_dbg",
        snapshot_root=(LAB / "fixtures" / "fixture_py_a").resolve(),
        database_path=LAB / "stores" / "dbg.db", manifest_hash="m",
    )
    info = await worker.start(spec)
    print("ctx:", info.provider_job_id)
    # 直接看 CLI 原始输出
    import subprocess, json

    env = {
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "USERPROFILE": os.environ.get("USERPROFILE", ""),
        "APPDATA": os.environ.get("APPDATA", ""),
        "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
    }
    out = subprocess.run(
        [CGD, "query", QUERY_FILES.format(lim=50), "--context", info.provider_job_id],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=60, cwd=str(LAB),
    )
    print("raw rc:", out.returncode)
    print("raw stdout:", repr((out.stdout or "")[:600]))
    print("raw stderr:", repr((out.stderr or "")[:300]))
    # 直接调用内部 _rows 看返回
    rows = await worker._rows(QUERY_FILES, {"lim": 50})
    print("files rows:", len(rows))
    rows = await worker._rows(QUERY_FUNCTIONS, {"lim": 50})
    print("functions rows:", len(rows))
    for r in rows[:5]:
        print("  ", r)
    calls = await worker._rows(QUERY_CALLS, {"lim": 50})
    print("calls rows:", len(calls))
    for c in calls[:5]:
        print("  ", c)


asyncio.run(main())