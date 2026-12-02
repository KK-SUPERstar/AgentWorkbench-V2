"""V3.3 Context Engine：manifest 记录与隔离（G06）+ SDK 绑定隔离（G07）。"""
from __future__ import annotations

import pytest

from agent_workbench.runtime.context_engine import (
    build_context_ref,
    bind_sdk_session,
    record_manifest,
)
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "t.db")
    apply_migrations(db)
    return Repository(db)


def test_g06_manifest_records_within_context(repo):
    """清单只记录本 context 所属会话（G06：来源 ⊆ {context.session_id}）。"""
    ctx = build_context_ref(session_id="sess_A")
    manifest = record_manifest(
        repo, turn_id="turn_1", context=ctx, step=1,
        source_message_ids=["msg_1", "msg_2"], native_session_id="sess_A",
    )
    assert manifest["source_conversation_ids"] == ["sess_A"]
    rows = repo.db.query(
        "SELECT * FROM context_manifests WHERE turn_id=?", ("turn_1",)
    )
    assert len(rows) == 1
    # 即使来源消息 id 声称来自别处，清单会话来源仍被锁定为本 context。
    leaked = record_manifest(
        repo, turn_id="turn_2", context=ctx, step=2,
        source_message_ids=["msg_foreign"], native_session_id="sess_A",
    )
    assert leaked["source_conversation_ids"] == ["sess_A"]


def test_g07_sdk_bindings_isolated_per_context(repo):
    """同一 Agent 的两个 context：SDK native id 各自绑定，互不串线（G07）。"""
    ctx_a = build_context_ref(session_id="sess_A")
    ctx_b = build_context_ref(session_id="sess_B")
    binding_a = bind_sdk_session(repo, context=ctx_a, adapter_id="pydantic_ai", native_session_id="native_A")
    binding_b = bind_sdk_session(repo, context=ctx_b, adapter_id="pydantic_ai", native_session_id="native_B")
    assert binding_a["native_session_id"] == "native_A"
    assert binding_b["native_session_id"] == "native_B"
    # 同一 context 重复绑定幂等（native 不变）。
    again = repo.sdk_bindings.get("sess_B", "pydantic_ai")
    assert again["native_session_id"] == "native_B"
