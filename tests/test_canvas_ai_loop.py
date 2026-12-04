"""G4：A04/A07/A13 后端部分（工具注册、画布引用核验、事件、会话隔离）。

真实 AI 工具调用链依赖模型；这里验证注册表、引用服务端核验与事件契约。
"""
from __future__ import annotations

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
                            nodes=[{"name": "repo", "path": "/tmp/ws"}],
                            edges=[], truncated=False, warnings=[])

    async def close(self):
        return None


def _service(tmp_path):
    from agent_workbench.application.services.canvas import CanvasService

    db = Database(tmp_path / "g4.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    repo.upsert_workspace("w_abc", "/tmp/ws")
    return CanvasService(repo, _Provider(), _Resolver(), data_root=tmp_path / "data")


# ---- A07：画布引用服务端核验（owner/revision/节点）----------------------

def test_canvas_refs_reject_wrong_revision(tmp_path):
    import asyncio

    service = _service(tmp_path)
    doc = asyncio.run(service.open_document("s1", kind="structure", title="S"))
    with pytest.raises(Exception, match="过期"):
        service.validate_canvas_refs("s1", [{
            "canvas_id": doc["id"], "node_id": doc["graph"]["nodes"][0]["id"],
            "canvas_revision": doc["revision"] + 1,
        }])


def test_canvas_refs_reject_foreign_conversation(tmp_path):
    import asyncio

    service = _service(tmp_path)
    doc = asyncio.run(service.open_document("s1", kind="structure", title="S"))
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
    import asyncio

    service = _service(tmp_path)
    doc = asyncio.run(service.open_document("s1", kind="structure", title="S"))
    node_id = doc["graph"]["nodes"][0]["id"]
    cleaned = service.validate_canvas_refs("s1", [{
        "canvas_id": doc["id"], "node_id": node_id,
        "canvas_revision": doc["revision"],
    }])
    assert cleaned[0]["node_id"] == node_id
    assert cleaned[0]["relative_path"] == "/tmp/ws"


def test_canvas_refs_reject_unknown_node(tmp_path):
    import asyncio

    service = _service(tmp_path)
    doc = asyncio.run(service.open_document("s1", kind="structure", title="S"))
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