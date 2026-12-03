"""R5 / A12：发布构建元数据与 /system/info 契约。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A12：
构建产物要能回答"当前跑的是哪一版"（commit、迁移版本、前端构建、依赖哈希），
页面诊断展示加载版本，防止源码已修但旧 EXE / 旧服务仍在运行。
"""

from __future__ import annotations

import json

from agent_workbench.api.state import RuntimeState
from agent_workbench.api.events import EventHub
from agent_workbench.api.logging_setup import LogHub
from agent_workbench.application.service import AppService
from agent_workbench.runtime.events import EventBus
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


class _StubService:
    def __init__(self, repo):
        self.repo = repo


def _state(tmp_path, *, web_dist: str | None = None) -> RuntimeState:
    db = Database(tmp_path / "info.db")
    apply_migrations(db)
    repo = Repository(db)
    service = _StubService(repo)
    return RuntimeState(
        service=service,
        hub=EventHub(EventBus(), None, LogHub(tmp_path)),
        log=LogHub(tmp_path),
        token="t",
        host="127.0.0.1",
        web_dist=web_dist,
    )


def test_info_exposes_owner_and_web_mode(tmp_path):
    state = _state(tmp_path)
    info = state.info()
    assert info["owner"] == "manual"
    assert info["web_mode"] is False
    assert info["db_version"] is not None


def test_info_reads_build_metadata_from_web_dist(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    payload = {
        "commit": "abc1234",
        "branch": "main",
        "migration_version": 25,
        "web_build": {"present": True, "index": "deadbeef", "assets": ["index-abc.js"]},
        "requirements_lock_sha256": "cafe",
    }
    (dist / "build-metadata.json").write_text(json.dumps(payload), encoding="utf-8")

    state = _state(tmp_path, web_dist=str(dist))
    info = state.info()
    assert info["build"]["commit"] == "abc1234"
    assert info["build"]["migration_version"] == 25


def test_info_without_metadata_omits_build(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_WORKBENCH_BUILD_METADATA", raising=False)
    state = _state(tmp_path)
    assert state.info()["build"] is None


def test_info_reads_build_metadata_from_env(tmp_path, monkeypatch):
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"commit": "env123", "migration_version": 25}), encoding="utf-8")
    monkeypatch.setenv("AGENT_WORKBENCH_BUILD_METADATA", str(meta))
    state = _state(tmp_path)
    assert state.info()["build"]["commit"] == "env123"


def test_build_metadata_script_collects_fields(tmp_path):
    import sys

    sys.path.insert(0, "scripts")
    import build_metadata

    data = build_metadata.collect()
    for key in ("commit", "branch", "migration_version", "web_build", "requirements_lock_sha256"):
        assert key in data, key
    assert isinstance(data["migration_version"], int)