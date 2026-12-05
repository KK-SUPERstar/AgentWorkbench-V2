"""G4：A04/A07/A13 后端部分（工具注册、画布引用核验、事件、会话隔离）。

真实 AI 工具调用链依赖模型；这里验证注册表、引用服务端核验与事件契约。
"""
from __future__ import annotations

import asyncio

import pytest

from agent_workbench.storage.canvas_repository import CanvasRepository
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.tools.registry import default_registry


def test_canvas_tools_registered():
    names = {spec.name for spec in default_registry().all()}
    for expected in (
        "codegraph_status", "codegraph_index", "codegraph_search",
        "codegraph_relations", "canvas_open", "canvas_get", "canvas_expand",
        "canvas_highlight", "canvas_patch",
    ):
        assert expected in names, expected


def test_canvas_tools_require_permission():
    """canvas_patch 需要 canvas_edit；read 工具需要 read。"""
    class _Session:
        permissions = {"read": True, "canvas_edit": False, "write": False, "terminal": False, "dangerous": False}
        tool_policy = {}

    class _Deps:
        session_id = "s1"
        canvas_service = None

    registry = default_registry()
    from pathlib import Path

    read_tools = registry.for_session(session=_Session(), workspace=Path("/tmp/ws"),
                                     collaboration_mode=None, group_mode=False)
    names = {spec.name for spec in read_tools}
    assert "canvas_open" in names
    assert "canvas_patch" not in names, "canvas_edit 未开启时不得暴露 canvas_patch"


class _Resolver:
    def __init__(self, workspace_root="/tmp/ws"):
        self.info = {
            "conversation_id": "direct:s1", "workspace_id": "w_abc",
            "workspace_root": workspace_root,
            "permissions": {"read": True, "canvas_edit": True},
        }

    def resolve(self, session_id):
        return dict(self.info)


class _Provider:
    async def start(self, spec):
        return type("P", (), {"provider_job_id": "j", "database_path": spec.database_path})()

    async def submit_index(self, spec):
        return "j"

    async def poll_index(self, job_id):
        return type("S", (), {"provider_job_id": job_id, "state": "ready",
                              "progress": {}, "error": None})()

    async def search(self, query, limit):
        return type("R", (), {"query": query, "nodes": [], "truncated": False})()

    async def project(self, request):
        from agent_workbench.codegraph.contracts import GraphSnapshot

        return GraphSnapshot(generation_id=request.get("generation_id"),
                            nodes=[
                                {"id": "n_file", "kind": "file",
                                 "label": "app.py", "path": "app.py",
                                 "origin": "cgc_static"},
                                {"id": "n_fn", "kind": "function",
                                 "label": "handler_a", "path": "app.py",
                                 "origin": "cgc_static"},
                            ],
                            edges=[], truncated=False, warnings=[])

    async def close(self):
        return None


def _service(tmp_path):
    from agent_workbench.application.services.canvas import CanvasService

    db = Database(tmp_path / "g4.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "app.py").write_text("def handler_a():\n    pass\n", encoding="utf-8")
    repo.upsert_workspace("w_abc", str(ws))
    return CanvasService(repo, _Provider(), _Resolver(str(ws)), data_root=tmp_path / "data")


# ---- A07：画布引用服务端核验（owner/revision/节点）----------------------

async def _open_and_wait(service, kind="structure", title="S"):
    """P0-03 异步契约：open_document 返回 loading → 同一事件循环内等索引完成。"""
    import asyncio
    import time

    doc = await service.open_document("s1", kind=kind, title=title)

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        fresh = service.repo.get_document(doc["id"])
        if fresh.get("status") == "ready":
            return fresh
        await asyncio.sleep(0.1)
    raise TimeoutError("索引作业未完成")


def test_canvas_refs_reject_wrong_revision(tmp_path):
    service = _service(tmp_path)
    doc = asyncio.run(_open_and_wait(service))
    with pytest.raises(Exception, match="过期"):
        service.validate_canvas_refs("s1", [{
            "canvas_id": doc["id"], "node_id": doc["graph"]["nodes"][0]["id"],
            "canvas_revision": doc["revision"] + 1,
        }])


def test_canvas_refs_reject_foreign_conversation(tmp_path):
    service = _service(tmp_path)
    doc = asyncio.run(_open_and_wait(service))
    # 另一会话的 conversation_id 必须被拒。
    foreign = _Resolver()
    foreign.info["conversation_id"] = "direct:other"
    service.resolver = foreign
    with pytest.raises(Exception, match="不属于"):
        service.validate_canvas_refs("s1", [{
            "canvas_id": doc["id"], "node_id": doc["graph"]["nodes"][0]["id"],
            "canvas_revision": doc["revision"],
        }])


def test_canvas_refs_accept_valid(tmp_path):
    service = _service(tmp_path)
    doc = asyncio.run(_open_and_wait(service))
    node_id = doc["graph"]["nodes"][0]["id"]
    cleaned = service.validate_canvas_refs("s1", [{
        "canvas_id": doc["id"], "node_id": node_id,
        "canvas_revision": doc["revision"],
    }])
    assert cleaned[0]["node_id"] == node_id
    assert cleaned[0]["relative_path"].endswith("app.py")


def test_canvas_refs_reject_unknown_node(tmp_path):
    service = _service(tmp_path)
    doc = asyncio.run(_open_and_wait(service))
    with pytest.raises(Exception, match="节点"):
        service.validate_canvas_refs("s1", [{
            "canvas_id": doc["id"], "node_id": "n_missing",
            "canvas_revision": doc["revision"],
        }])


# ---- A13：事件契约与会话隔离 ---------------------------------------------

def test_canvas_events_registered():
    from agent_workbench.events.catalog import CATALOG

    for kind in (
        "codegraph.index.started", "codegraph.index.progress",
        "codegraph.index.finished", "canvas.opened", "canvas.updated",
        "canvas.view.updated", "canvas.deleted",
    ):
        assert kind in CATALOG, kind