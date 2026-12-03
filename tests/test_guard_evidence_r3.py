"""R3 / A04：内容证据驱动的重复读取判定。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A04：

- 旧实现用 ``status == success and bool(text.strip())`` 当"进展"，
  同一 ``read_file`` 指纹循环 10 次、每次 progressed=True 全部放行。
- 新实现分离"工具调用成功"与"获得新证据"：读取证据键 = 规范化路径/范围/符号
  + 内容摘要。内容未变才拦截；文件变更、分段阅读、多文件扫描都正常放行。

测试经真实 ``ExecutionPipeline`` 回调（on_tool_call / on_tool_result）驱动，
不直接向 Guard 传手工 progressed=False。
"""

from __future__ import annotations

import asyncio
import json

import pytest

from agent_workbench.domain.entities import ModelConfig, Session, Turn
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_pipeline import ExecutionPipeline
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.runtime.session_worker import SessionWorker
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "guard.db")
    apply_migrations(db)
    return Repository(db)


def _manager(tmp_path, repo: Repository) -> RuntimeManager:
    bus = EventBus()
    bus.set_journal(repo.events)
    return RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=bus,
        conversations=ConversationManager(tmp_path / "conversations.db"),
        memory=MemoryService(tmp_path / "memory.db", project_id="test"),
    )


def _worker(repo: Repository, manager, session_id: str = "s1") -> SessionWorker:
    return SessionWorker(
        session_id=session_id,
        repo=repo,
        bus=manager.bus,
        event_bus=manager.event_bus,
        conversations=manager.conversations,
        credentials=manager.credentials,
        manager=manager,
        inference_semaphore=asyncio.Semaphore(1),
    )


def _turn(repo: Repository, turn_id: str = "t1") -> Turn:
    return repo.turns.create(
        turn_id=turn_id, session_id="s1", trigger="user", chain_depth=0,
        trace_id="tr", correlation_id="tr", root_turn_id=turn_id, status="running",
    )


def _read_result(call_id: str, tool: str, content: str) -> dict:
    """模拟适配器回调：成功 + 有内容（旧实现会把它当成进展）。"""
    return {
        "call_id": call_id,
        "tool_name": tool,
        "content": json.dumps({"status": "success", "tool": tool, "stdout": content}),
        "outcome": "success",
    }


class _Harness:
    """把 worker/pipeline/guard 接好，并提供一次完整工具调用的驱动方法。"""

    def __init__(self, tmp_path):
        self.repo = _repo(tmp_path)
        model = self.repo.models.create(ModelConfig(
            id="m1", display_name="T", provider="openai",
            base_url="http://127.0.0.1:1/v1", model_id="local",
        ))
        self.repo.sessions.create(Session(
            id="s1", name="s1", model_config_id=model.id,
            model_snapshot=model.snapshot(),
        ))
        self.manager = _manager(tmp_path, self.repo)
        self.worker = _worker(self.repo, self.manager)
        self.turn = _turn(self.repo)
        self.pipeline: ExecutionPipeline = self.worker._pipeline
        self.worker._guard = self.pipeline.build_guard(self.turn)
        self.guard = self.worker._guard
        self._n = 0

    def call(self, tool: str, args: dict, content: str) -> str:
        """跑一次 tool_call + tool_result，返回 Guard 的放行/拦截结果。"""
        self._n += 1
        call_id = f"call-{self._n}"
        self.pipeline.on_tool_call(self.turn, {
            "call_id": call_id, "tool_name": tool, "args": args,
        })
        row = self.repo.db.query_one(
            "SELECT status FROM tool_calls WHERE session_id=? AND call_id=?",
            ("s1", call_id),
        )
        if row is not None and row["status"] == "denied":
            return "blocked"
        self.pipeline.on_tool_result(self.turn, _read_result(call_id, tool, content))
        return "allowed"


@pytest.mark.asyncio
async def test_same_content_repeated_reads_are_blocked(tmp_path):
    """同一文件同一内容反复读取：达到阈值后拦截（旧实现 10 次全放行）。"""
    h = _Harness(tmp_path)
    try:
        results = [
            h.call("read_file", {"path": "src/app.py"}, "def main(): pass\n")
            for _ in range(5)
        ]
        assert results[:2] == ["allowed", "allowed"]
        assert "blocked" in results[2:], results
    finally:
        await h.manager.shutdown()


@pytest.mark.asyncio
async def test_changed_file_content_is_allowed(tmp_path):
    """文件内容更新后再次读取 = 新证据，必须放行。"""
    h = _Harness(tmp_path)
    try:
        assert h.call("read_file", {"path": "src/app.py"}, "v1\n") == "allowed"
        assert h.call("read_file", {"path": "src/app.py"}, "v1\n") == "allowed"
        # 内容变了（文件被修改）
        assert h.call("read_file", {"path": "src/app.py"}, "v2 changed\n") == "allowed"
        assert h.call("read_file", {"path": "src/app.py"}, "v2 changed\n") == "allowed"
        assert h.call("read_file", {"path": "src/app.py"}, "v3 changed again\n") == "allowed"
    finally:
        await h.manager.shutdown()


@pytest.mark.asyncio
async def test_segmented_reads_are_allowed(tmp_path):
    """分段阅读（不同 offset/limit）不是重复读取。"""
    h = _Harness(tmp_path)
    try:
        for index in range(6):
            decision = h.call(
                "read_file",
                {"path": "src/big.py", "offset": index * 100, "limit": 100},
                f"chunk-{index}\n",
            )
            assert decision == "allowed", (index, decision)
    finally:
        await h.manager.shutdown()


@pytest.mark.asyncio
async def test_multi_file_scan_is_allowed(tmp_path):
    """多文件扫描：不同路径互不影响。"""
    h = _Harness(tmp_path)
    try:
        for index in range(8):
            decision = h.call(
                "read_file", {"path": f"src/mod{index}.py"}, f"module {index}\n",
            )
            assert decision == "allowed", (index, decision)
    finally:
        await h.manager.shutdown()


@pytest.mark.asyncio
async def test_failed_read_is_not_progress(tmp_path):
    """读取失败（无内容）不算证据，也不应把后续正常读取误判为重复。"""
    h = _Harness(tmp_path)
    try:
        h.call("read_file", {"path": "src/x.py"}, "")
        assert h.call("read_file", {"path": "src/x.py"}, "content\n") == "allowed"
    finally:
        await h.manager.shutdown()


def test_request_key_ignores_volatile_args():
    from agent_workbench.runtime.guard import ExecutionGuard

    key_a = ExecutionGuard.read_request_key("read_file", {"path": "a.py", "timestamp": 1})
    key_b = ExecutionGuard.read_request_key("read_file", {"path": "a.py", "timestamp": 999})
    assert key_a == key_b
    key_c = ExecutionGuard.read_request_key("read_file", {"path": "b.py"})
    assert key_a != key_c