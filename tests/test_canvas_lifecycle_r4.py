"""R4 真实故障注入（规格 §8）：状态机、原子发布、取消、恢复、完整性、stale。

真实部分：SQLite（Migration 27）、CAS、事务、事件目录。
注入部分：provider 事实用显式标注的 fake；进程级故障用真实
CgcWorker（不存在可执行文件 → 真实 FileNotFoundError）。
"""
from __future__ import annotations

import asyncio

import pytest

from agent_workbench.application.services.canvas import CanvasService
from agent_workbench.codegraph.contracts import GraphSnapshot, IndexGenerationSpec
from agent_workbench.storage.canvas_repository import CanvasRepository
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations


class _Resolver:
    def __init__(self, workspace_root="/tmp/ws"):
        self.info = {
            "conversation_id": "direct:s1", "workspace_id": "w_abc",
            "workspace_root": workspace_root,
            "permissions": {"read": True, "canvas_edit": True},
        }

    def resolve(self, session_id):
        return dict(self.info)


class _FakeProvider:
    """显式标注的 fake：返回非空事实（真实上限由 CGC 决定）。"""

    def __init__(self, facts=True):
        self.facts = facts
        self.calls = 0

    async def start(self, spec):
        self.calls += 1
        return type("P", (), {"provider_job_id": "job_x", "database_path": spec.database_path})()

    async def submit_index(self, spec):
        return "job_x"

    async def poll_index(self, job_id):
        return type("S", (), {"provider_job_id": job_id, "state": "ready",
                              "progress": {}, "error": None})()

    async def search(self, query, limit):
        return type("R", (), {"query": query, "nodes": [], "truncated": False})()

    async def project(self, request):
        if not self.facts:
            return GraphSnapshot(generation_id=None, nodes=[], edges=[],
                              truncated=False, warnings=["no facts"])
        return GraphSnapshot(
            generation_id=request.get("generation_id"),
            nodes=[
                {"id": "n_file", "kind": "file", "label": "app.py",
                 "origin": "cgc_static", "source_refs": []},
                {"id": "n_fn", "kind": "function", "label": "handler_a",
                 "origin": "cgc_static", "source_refs": []},
            ],
            edges=[{"id": "e1", "source": "n_fn", "target": "n_file",
                    "kind": "calls", "origin": "cgc_static", "evidence": []}],
            truncated=False, warnings=[],
        )

    async def close(self):
        return None


@pytest.fixture()
def env(tmp_path):
    db = Database(tmp_path / "r4.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    repo.upsert_workspace("w_abc", "/tmp/ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    (tmp_path / "ws" / "app.py").write_text("def handler_a():\n    pass\n", encoding="utf-8")
    resolver = _Resolver(workspace_root=str(tmp_path / "ws"))
    service = CanvasService(repo, _FakeProvider(), resolver,
                           data_root=tmp_path / "data", event_bus=_Bus())
    return service, repo, resolver, tmp_path


class _Bus:
    def __init__(self):
        self.events = []

    def emit(self, kind, session_id=None, **data):
        self.events.append((kind, data))


# ---- 状态机 happy path + 原子发布 ------------------------------------------

@pytest.mark.asyncio
async def test_full_state_machine_to_ready(env):
    service, repo, _resolver, _tmp = env
    result = await service.request_index("s1")
    # P0-03：request_index 受理即返回 queued；等待后台 Worker 完成
    import asyncio, time
    job_id = result["job_id"]
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        job = repo.get_job(job_id)
        if job["state"] in ("ready", "failed"):
            break
        await asyncio.sleep(0.1)
    assert job["state"] == "ready", job["state"]
    generation = repo.get_workspace("w_abc")["active_generation_id"]
    gen = repo.db.query_one("SELECT * FROM codegraph_generations WHERE id=?", (generation,))
    assert gen["state"] == "ready"


@pytest.mark.asyncio
async def test_concurrent_same_manifest_merges(env):
    service, repo, _resolver, _tmp = env
    first = await service.request_index("s1")
    # 等待第一个索引完成
    import asyncio, time
    job = repo.get_job(first["job_id"])
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and job["state"] not in ("ready", "failed"):
        await asyncio.sleep(0.1)
        job = repo.get_job(first["job_id"])
    second = await service.request_index("s1")
    assert second.get("reused") is True


# ---- 失败注入（provider 抛异常）-------------------------------------------

@pytest.mark.asyncio
async def test_provider_failure_marks_failed_and_keeps_no_ready(env, monkeypatch):
    service, repo, _resolver, _tmp = env

    class _Boom:
        async def start(self, spec):
            raise RuntimeError("CGC 查询失败")

        async def project(self, request):
            raise RuntimeError("never")

    service.provider = _Boom()
    result = await service.request_index("s1")
    # P0-03：后台执行失败；等待终态
    import asyncio, time
    job = repo.get_job(result["job_id"])
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and job["state"] not in ("ready", "failed"):
        await asyncio.sleep(0.1)
        job = repo.get_job(result["job_id"])
    assert job["state"] == "failed", job["state"]
    # 失败后无 ready generation（active 指针保持为空/旧代）
    gen = repo.db.query_one(
        "SELECT * FROM codegraph_generations WHERE workspace_id='w_abc' "
        "ORDER BY created_at DESC LIMIT 1")
    assert gen is not None and gen["state"] == "failed"
    ws = repo.get_workspace("w_abc")
    assert ws["active_generation_id"] != gen["id"]


# ---- 进程级真实故障（真实 CgcWorker，缺失可执行文件）-----------------------

@pytest.mark.asyncio
async def test_real_worker_missing_executable_fails(tmp_path):
    """真实进程级故障：executable 不存在 → FileNotFoundError → job failed。"""
    from agent_workbench.codegraph.cgc_worker import CgcWorker

    db = Database(tmp_path / "real.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    repo.upsert_workspace("w_real", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir(exist_ok=True)
    (tmp_path / "ws" / "app.py").write_text("def a(): pass\n", encoding="utf-8")
    # 真实进程级故障：可执行文件缺失 → provider 构造即 FileNotFoundError（fail-closed）。
    with pytest.raises(FileNotFoundError):
        CgcWorker(executable=str(tmp_path / "missing" / "cgc.exe"), data_root=tmp_path)

    # provider 缺失（未安装 CGC）→ request_index 真实失败，不伪造 ready。
    service = CanvasService(
        repo, None,
        _Resolver(workspace_root=str(tmp_path / "ws")),
        data_root=tmp_path / "data",
    )
    with pytest.raises(Exception, match="CGC_UNAVAILABLE|未安装"):
        await service.request_index("s1")


# ---- 完整性：无事实非空工作区 → INDEX_INCOMPLETE ---------------------------

@pytest.mark.asyncio
async def test_empty_facts_on_nonempty_workspace_fails(env):
    service, repo, _resolver, _tmp = env
    service.provider = _FakeProvider(facts=False)
    result = await service.request_index("s1")
    import asyncio, time
    job = repo.get_job(result["job_id"])
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and job["state"] not in ("ready", "failed"):
        await asyncio.sleep(0.1)
        job = repo.get_job(result["job_id"])
    assert job["state"] == "failed", job["state"]


# ---- 取消 --------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cancel_non_terminal(env):
    service, repo, _resolver, _tmp = env
    result = await service.request_index("s1")
    assert result["state"] == "queued"  # P0-03：快速受理
    # 取消仍在 queued 的作业（异步契约：非终态可取消）
    out = service.cancel_index("s1", result["job_id"])
    assert out["ok"] is True
    assert out["state"] == "cancelled"


def test_cancel_unknown_job(env):
    service, _repo, _resolver, _tmp = env
    with pytest.raises(KeyError):
        service.cancel_index("s1", "cgj_missing")


# ---- 崩溃恢复 ---------------------------------------------------------------

def test_crash_recovery_marks_interrupted(env):
    service, repo, _resolver, _tmp = env
    # 模拟崩溃：手工留一个 indexing 作业（不发布 ready）
    dead_gen = repo.create_generation("w_abc", "m_dead", "cgc-0.6.13", "falkordb", "rel/db")
    repo.create_job("w_abc", dead_gen, "direct:s1")
    job = repo.db.query_one(
        "SELECT id FROM codegraph_jobs ORDER BY created_at DESC LIMIT 1")
    repo.update_job(job["id"], "indexing")
    n = service.recover_interrupted()
    assert n >= 1
    row = repo.db.query_one(
        "SELECT state FROM codegraph_jobs WHERE state='interrupted'")
    assert row is not None


# ---- stale：工作区变更后不投影旧代 -----------------------------------------

@pytest.mark.asyncio
async def test_stale_after_workspace_change(env):
    service, repo, _resolver, tmp = env
    await service.request_index("s1")
    import asyncio, time
    row = repo.db.query_one(
        "SELECT id FROM codegraph_jobs WHERE workspace_id='w_abc' "
        "ORDER BY created_at DESC LIMIT 1")
    job = repo.get_job(row["id"])
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and job["state"] != "ready":
        await asyncio.sleep(0.1)
        job = repo.get_job(job["id"])
    assert job["state"] == "ready"
    # 修改工作树
    (tmp / "ws" / "app.py").write_text("def changed():\n    pass\n", encoding="utf-8")
    doc = await service.open_document("s1", kind="structure", title="S")
    assert doc["status"] == "stale"
    assert doc["reason"].startswith("INDEX_STALE")