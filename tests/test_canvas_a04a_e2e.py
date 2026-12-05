"""A04a（轻量确定性）：真实 ToolRegistry + 真实 CGC Worker + 真实落库。

仅模拟 LLM 的工具选择（直接按确定性序列调用注册表函数）；A04b 真实模型另行标记。
fixture 在 tmp_path 内创建（每测试独立），消除共享 LAB 路径与 CGC context
名（workspace 哈希）的跨测试交叉污染。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_workbench.application.services.canvas import CanvasService  # noqa: E402
from agent_workbench.codegraph.cgc_worker import CgcWorker  # noqa: E402
from agent_workbench.storage.canvas_repository import CanvasRepository  # noqa: E402
from agent_workbench.storage.database import Database  # noqa: E402
from agent_workbench.storage.migrations import apply_migrations  # noqa: E402
from agent_workbench.tools.context import SessionDeps  # noqa: E402
from agent_workbench.tools.registry import default_registry  # noqa: E402

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")


def _make_fixture(root: Path) -> Path:
    """每测试独立 fixture（tmp_path 内）。"""
    fx = root / "fixture"
    fx.mkdir(parents=True, exist_ok=True)
    (fx / "app.py").write_text(
        'from helpers import helper_b\n\n'
        'def handler_a():\n    return helper_b("x")\n\n'
        'class TinyService:\n    def run(self):\n        return handler_a()\n',
        encoding="utf-8",
    )
    (fx / "helpers.py").write_text(
        'def helper_b(payload):\n    return {"ok": payload, "marker": "unique_py_a"}\n',
        encoding="utf-8",
    )
    return fx


class _Resolver:
    def __init__(self, workspace_id: str, workspace_root: str):
        self.info = {
            "conversation_id": "direct:s_a04a", "workspace_id": workspace_id,
            "workspace_root": workspace_root,
            "permissions": {"read": True, "canvas_edit": False},
        }

    def resolve(self, session_id):
        return dict(self.info)


@pytest.fixture()
def env(tmp_path):
    db = Database(tmp_path / "a04a.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    fixture = _make_fixture(tmp_path)
    worker = CgcWorker(executable=CGD, data_root=tmp_path / "cgdata")
    service = CanvasService(repo, worker, _Resolver("w_a04a", str(fixture)),
                           data_root=tmp_path / "cgdata")
    return service, repo, worker, fixture


@pytest.mark.asyncio
async def test_a04a_tool_chain_real_cgc(env):
    """codegraph_index → canvas_open：真实 CGC 图谱、落库、事件、引用注入。"""
    service, repo, worker, fixture = env
    seen: list[str] = []

    def _on_event(event):
        seen.append(event.kind)

    service.event_bus.subscribe(_on_event)

    deps = SessionDeps(
        session_id="s_a04a", session_name="A04a",
        workspace_root=fixture,
        permissions={"read": True, "canvas_edit": False},
        attachments_dir="",
        canvas_service=service,
    )
    ctx = SimpleNamespace(deps=deps)
    registry = default_registry()

    specs = registry.for_session(
        session=deps, workspace=fixture,
        collaboration_mode=None, group_mode=False,
    )
    names = {s.name for s in specs}
    assert {"codegraph_index", "canvas_open"} <= names

    await registry.callable_for("codegraph_index")(ctx, force=False)

    # P0-03：codegraph_index 受理即返回（queued）；等待后台索引完成
    import asyncio
    import time

    job = repo.db.query_one(
        "SELECT id FROM codegraph_jobs WHERE workspace_id=? "
        "ORDER BY created_at DESC LIMIT 1", ("w_a04a",))
    job_id = job["id"]
    deadline = time.monotonic() + 240.0
    while time.monotonic() < deadline:
        job = repo.get_job(job_id)
        if job["state"] in ("ready", "failed"):
            break
        await asyncio.sleep(2)
    assert job["state"] == "ready", job["state"]

    # canvas_open：索引 ready 后真实图谱投影
    result = json.loads(await registry.callable_for("canvas_open")(
        ctx, kind="structure", title="后端结构图"))
    assert result["status"] == "ready", result
    assert result["node_count"] > 0

    doc_id = result["canvas_id"]
    full = repo.get_document(doc_id)
    assert full["status"] == "ready"
    kinds = {n["kind"] for n in full["graph"]["nodes"]}
    assert {"file", "function", "class"} <= kinds, kinds

    assert "canvas.opened" in seen, seen

    node_id = next(n["id"] for n in full["graph"]["nodes"] if n["kind"] == "function")
    cleaned = service.validate_canvas_refs("s_a04a", [{
        "canvas_id": doc_id, "node_id": node_id,
        "canvas_revision": full["revision"],
    }])
    assert cleaned and cleaned[0]["node_id"] == node_id
    assert cleaned[0]["relative_path"].endswith("app.py")


@pytest.mark.asyncio
async def test_a04a_permission_denied(env):
    """无 read 权限：工具不注册（权限过滤），无画布副作用。"""
    service, repo, worker, fixture = env

    class _NoRead:
        permissions = {"read": False, "canvas_edit": False}
        tool_policy = {}

    specs = default_registry().for_session(
        session=_NoRead(), workspace=fixture,
        collaboration_mode=None, group_mode=False,
    )
    names = {s.name for s in specs}
    assert "canvas_open" not in names, "无 read 权限不得暴露 canvas_open"


@pytest.mark.asyncio
async def test_a04a_canvas_edit_required_for_patch(env):
    """canvas_edit 独立开关：未开启时 canvas_patch 不注册。"""
    service, repo, worker, fixture = env
    specs = default_registry().for_session(
        session=SimpleNamespace(permissions={"read": True, "canvas_edit": False},
                              tool_policy={}),
        workspace=fixture,
        collaboration_mode=None, group_mode=False,
    )
    names = {s.name for s in specs}
    assert "canvas_patch" not in names, "canvas_edit 未开启不得暴露 canvas_patch"