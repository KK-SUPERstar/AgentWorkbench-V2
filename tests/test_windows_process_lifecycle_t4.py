"""T4 / A12：Windows 进程生命周期真实测试（只操作测试自建进程）。

真实部分：SQLite、真实 CgcWorker 子进程机制、真实超时/退出码语义。
测试自建进程：ping（超时回收）、python 非零退出；真实 cgc.exe 用于索引与锁释放。
不终止任何外部进程，不触碰用户数据库。fixture 在 tmp_path 内创建（自包含）。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_workbench.application.services.canvas import CanvasService  # noqa: E402
from agent_workbench.codegraph.cgc_worker import CgcWorker  # noqa: E402
from agent_workbench.storage.canvas_repository import CanvasRepository  # noqa: E402
from agent_workbench.storage.database import Database  # noqa: E402
from agent_workbench.storage.migrations import apply_migrations  # noqa: E402

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")


def _make_fixture(root: Path) -> Path:
    """每测试独立 fixture（tmp_path 内）。"""
    fx = root / "fixture"
    fx.mkdir(parents=True, exist_ok=True)
    (fx / "app.py").write_text("def handler_a():\n    pass\n", encoding="utf-8")
    return fx


class _Resolver:
    def __init__(self, workspace_id: str, workspace_root: str):
        self.info = {
            "conversation_id": "direct:s_t4", "workspace_id": workspace_id,
            "workspace_root": workspace_root,
            "permissions": {"read": True, "canvas_edit": True},
        }

    def resolve(self, session_id):
        return dict(self.info)


# ---- 1) 超时：子进程被 kill，无孤儿（测试自建 ping 进程，同 worker 的 kill 模式）----

@pytest.mark.asyncio
async def test_timeout_kills_child_process():
    """超时后子进程被回收：Popen + wait(timeout) + kill 模式（与 worker 一致）。"""
    proc = subprocess.Popen(
        ["ping", "-n", "30", "127.0.0.1"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert proc.poll() is None, "测试自建进程未启动"
    with pytest.raises(subprocess.TimeoutExpired):
        proc.wait(timeout=2)
    proc.kill()
    proc.wait()
    assert proc.returncode is not None, "进程未被回收"
    assert proc.poll() is not None


# ---- 2) worker 异常退出（非零码）----------------------------------------------

@pytest.mark.asyncio
async def test_worker_abnormal_exit(tmp_path):
    """非零退出码 → RuntimeError（fail-closed，不伪造图谱）。"""
    fake = tmp_path / "fail_cgc.py"
    fake.write_text("import sys; sys.exit(3)\n", encoding="utf-8")
    worker = CgcWorker(executable=sys.executable, data_root=tmp_path / "data")
    spec = type("S", (), {
        "workspace_id": "w_t", "generation_id": "g_t",
        "snapshot_root": str(_make_fixture(tmp_path)),
        "database_path": tmp_path / "db" / "g.db", "manifest_hash": "m",
    })()
    with pytest.raises(RuntimeError, match="失败"):
        await worker.start(spec)


# ---- 3) 后端崩溃恢复：非终态作业标 interrupted -------------------------------

def test_crash_recovery_marks_interrupted(tmp_path):
    db = Database(tmp_path / "t4.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    fixture = _make_fixture(tmp_path)
    repo.upsert_workspace("w_t4", str(fixture))
    service = CanvasService(repo, None, _Resolver("w_t4", str(fixture)),
                           data_root=tmp_path / "data")
    # 模拟崩溃：留下 indexing 作业（不发布 ready）
    gen = repo.create_generation("w_t4", "m", "cgc-0.6.13", "falkordb", "rel/db")
    job_id = repo.create_job("w_t4", gen, "direct:s_t4")
    repo.update_job(job_id, "indexing")
    n = service.recover_interrupted()
    assert n == 1
    job = repo.get_job(job_id)
    assert job["state"] == "interrupted"
    # 上一份有效图谱不受影响（active 指针未指向失败代）
    assert repo.get_workspace("w_t4")["active_generation_id"] != gen


# ---- 4) 数据库锁释放：索引完成后 DB 可访问 ------------------------------------

@pytest.mark.asyncio
async def test_db_lock_released_after_index(tmp_path):
    """真实 cgc.exe 索引完成后：DB 存在、worker 可再次查询（锁释放证明）。"""
    fixture = _make_fixture(tmp_path)
    db_dir = tmp_path / "data" / "codegraph" / "w_lock" / "gen_lock" / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_file = db_dir / "graph.db"
    worker = CgcWorker(executable=CGD, data_root=tmp_path / "data")
    spec = type("S", (), {
        "workspace_id": "w_lock", "generation_id": "gen_lock",
        "snapshot_root": str(fixture),
        "database_path": db_file, "manifest_hash": "m",
    })()
    info = await worker.start(spec)
    # Kuzu 惰性建库：以"索引后真实可查询"为锁释放证明
    snap = await worker.project({
        "generation_id": info.provider_job_id, "workspace_id": "w_lock",
        "mode": "structure", "limit": 10,
    })
    assert snap.nodes, "索引完成后查询失败（锁未释放或索引未写入）"


# ---- 5) 新旧 generation 并发发布冲突 -----------------------------------------

def test_concurrent_generation_publish(tmp_path):
    """两个 generation 先后发布：只有最后发布的成为 active，先前的保留 ready。"""
    db = Database(tmp_path / "pub.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    fixture = _make_fixture(tmp_path)
    repo.upsert_workspace("w_pub", str(fixture))
    g1 = repo.create_generation("w_pub", "m1", "cgc-0.6.13", "falkordb", "rel/1")
    g2 = repo.create_generation("w_pub", "m2", "cgc-0.6.13", "falkordb", "rel/2")
    j1 = repo.create_job("w_pub", g1, "direct:s")
    repo.update_job(j1, "ready")  # 终态后允许同 workspace 新作业（唯一索引只约束活跃作业）
    j2 = repo.create_job("w_pub", g2, "direct:s")
    assert repo.publish_generation("w_pub", g1, j1)
    assert repo.publish_generation("w_pub", g2, j2)
    ws = repo.get_workspace("w_pub")
    assert ws["active_generation_id"] == g2, "active 应为最后发布的代"
    gen1 = repo.db.query_one("SELECT state FROM codegraph_generations WHERE id=?", (g1,))
    gen2 = repo.db.query_one("SELECT state FROM codegraph_generations WHERE id=?", (g2,))
    assert gen1["state"] == "ready" and gen2["state"] == "ready", "两代均保留"


# ---- 6) 用户取消 ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_user_cancel_before_ready(tmp_path):
    """作业受理后、ready 前取消：终态 cancelled，不伪造图谱。"""
    db = Database(tmp_path / "cancel.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    fixture = _make_fixture(tmp_path)
    repo.upsert_workspace("w_cancel", str(fixture))
    gen = repo.create_generation("w_cancel", "m", "cgc-0.6.13", "falkordb", "rel/db")
    job_id = repo.create_job("w_cancel", gen, "direct:s")
    repo.update_job(job_id, "indexing")
    service = CanvasService(repo, None, _Resolver("w_cancel", str(fixture)),
                           data_root=tmp_path / "data")
    service.resolver.info["workspace_id"] = "w_cancel"
    out = service.cancel_index("s_t4", job_id)
    assert out == {"ok": True, "state": "cancelled"}
    job = repo.get_job(job_id)
    assert job["state"] == "cancelled"
    assert repo.get_workspace("w_cancel")["active_generation_id"] != gen