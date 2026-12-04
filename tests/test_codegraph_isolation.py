"""R2：物理隔离单元测试（规格 §6）。纯逻辑，不需要 CGC。"""
from __future__ import annotations

import pytest

from agent_workbench.codegraph.isolation import (
    IsolationViolation,
    generation_store_root,
    verify_db_binding,
    workspace_store_root,
)


class _Spec:
    def __init__(self, workspace_id: str, generation_id: str):
        self.workspace_id = workspace_id
        self.generation_id = generation_id


def test_store_roots_are_workspace_scoped(tmp_path):
    a = generation_store_root(tmp_path, "w_aaa", "gen_1")
    b = generation_store_root(tmp_path, "w_bbb", "gen_1")
    assert a != b
    assert a.is_relative_to(tmp_path / "codegraph" / "w_aaa")
    assert b.is_relative_to(tmp_path / "codegraph" / "w_bbb")


def test_verify_binding_accepts_in_root(tmp_path):
    spec = _Spec("w_aaa", "gen_1")
    db = generation_store_root(tmp_path, "w_aaa", "gen_1") / "db" / "graph.db"
    info = verify_db_binding(
        spec, expected_db_path=db, allowed_root=tmp_path / "codegraph",
        context_name="aw_w_aaa_gen_1",
    )
    assert info["isolation"] == "verified"


def test_verify_binding_rejects_global_cgc(tmp_path):
    spec = _Spec("w_aaa", "gen_1")
    db = tmp_path / "global" / "kuzudb"
    with pytest.raises(IsolationViolation):
        verify_db_binding(
            spec, expected_db_path=db, allowed_root=tmp_path / "codegraph",
            context_name="aw_w_aaa_gen_1",
        )


def test_verify_binding_rejects_bad_context(tmp_path):
    spec = _Spec("w_aaa", "gen_1")
    db = generation_store_root(tmp_path, "w_aaa", "gen_1") / "db" / "graph.db"
    with pytest.raises(IsolationViolation):
        verify_db_binding(
            spec, expected_db_path=db, allowed_root=tmp_path / "codegraph",
            context_name="global",
        )


def test_verify_binding_rejects_path_escape(tmp_path):
    spec = _Spec("w_aaa", "gen_1")
    db = tmp_path / "elsewhere" / "graph.db"
    with pytest.raises(IsolationViolation):
        verify_db_binding(
            spec, expected_db_path=db, allowed_root=tmp_path / "codegraph",
            context_name="aw_w_aaa_gen_1",
        )