from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agent_workbench.adapters import codex_native
from agent_workbench.adapters.codex_native import (
    CodexNativeAdapter,
    CodexPolicy,
    CodexThreadStore,
)
from agent_workbench.adapters.registry import AGENT_ROUTES, create_adapter
from agent_workbench.adapters.base import AdapterNotAvailable
from agent_workbench.application.codex_accounts import normalize_account


def _session(**overrides):
    values = {
        "id": "sess-test",
        "workspace_path": r"C:\work",
        "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
        "adapter_type": "codex",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _adapter(**overrides) -> CodexNativeAdapter:
    return CodexNativeAdapter(session=_session(**overrides), thread_store=CodexThreadStore.__new__(CodexThreadStore))


# ---- policy -------------------------------------------------------------
def test_policy_read_only_by_default():
    policy = CodexPolicy.from_permissions({"read": True})
    assert policy.sandbox == "read-only"
    assert policy.command_decision() == "decline"
    assert policy.file_change_decision() == "decline"


def test_policy_terminal_and_write():
    policy = CodexPolicy.from_permissions({"read": True, "write": True, "terminal": True})
    assert policy.sandbox == "workspace-write"
    assert policy.command_decision() == "accept"
    assert policy.file_change_decision() == "accept"


def test_policy_dangerous_unlocks_network_grant():
    policy = CodexPolicy.from_permissions({"read": True, "write": True, "terminal": True, "dangerous": True})
    assert policy.sandbox == "danger-full-access"
    granted = policy.permissions_response(
        {"permissions": {"network": {"enabled": True}, "fileSystem": {"write": ["C:\\x"]}}}
    )
    assert granted["permissions"]["network"] == {"enabled": True}
    denied = CodexPolicy.from_permissions({"read": True}).permissions_response(
        {"permissions": {"network": {"enabled": True}}}
    )
    assert denied["permissions"] == {}


# ---- thread store -------------------------------------------------------
def test_thread_store_scoped_by_home(tmp_path):
    store = CodexThreadStore(tmp_path / "threads.json")
    store.set("sess", "shared:C:/u/.codex", "thread-1")
    assert store.get("sess", "shared:C:/u/.codex") == "thread-1"
    assert store.get("sess", "isolated:C:/app") is None
    reloaded = CodexThreadStore(tmp_path / "threads.json")
    assert reloaded.get("sess", "shared:C:/u/.codex") == "thread-1"


# ---- notification mapping ----------------------------------------------
def test_command_execution_maps_to_tool_events():
    adapter = _adapter()
    adapter._thread_id = "t1"
    events: list = []
    adapter.set_event_handler(lambda event: events.append(event))

    adapter._on_notification(
        "item/started",
        {
            "threadId": "t1",
            "item": {
                "type": "commandExecution",
                "id": "i1",
                "command": "python -m pytest -q",
                "cwd": r"C:\work",
            },
        },
    )
    adapter._on_notification(
        "item/completed",
        {
            "threadId": "t1",
            "item": {
                "type": "commandExecution",
                "id": "i1",
                "status": "completed",
                "exitCode": 0,
                "aggregatedOutput": "... 4 passed",
                "command": "python -m pytest -q",
            },
        },
    )

    kinds = [event.kind for event in events]
    assert kinds == ["tool_call", "tool_result"]
    assert events[0].data["tool_name"] == "codex.shell"
    payload = json.loads(events[1].data["content"])
    assert payload["status"] == "success"
    assert payload["exit_code"] == 0
    assert "4 passed" in payload["stdout"]


def test_agent_message_delta_and_completion():
    adapter = _adapter()
    adapter._thread_id = "t1"
    events: list = []
    adapter.set_event_handler(lambda event: events.append(event))

    adapter._on_notification("item/agentMessage/delta", {"threadId": "t1", "delta": "你"})
    adapter._on_notification(
        "item/completed",
        {"threadId": "t1", "item": {"type": "agentMessage", "id": "m1", "text": "你好"}},
    )
    adapter._on_notification(
        "turn/completed",
        {"threadId": "t1", "turn": {"id": "turn-1", "status": "completed"}},
    )

    assert [event.kind for event in events] == ["text_delta", "turn_completed"]
    assert adapter._state.messages == ["你好"]
    assert adapter._state.done.is_set()
    assert adapter._state.status == "completed"


def test_foreign_thread_notifications_are_ignored():
    adapter = _adapter()
    adapter._thread_id = "t1"
    adapter._on_notification(
        "turn/completed", {"threadId": "other", "turn": {"id": "x", "status": "completed"}}
    )
    assert not adapter._state.done.is_set()


def test_interrupted_turn_marks_cancelled():
    adapter = _adapter()
    adapter._thread_id = "t1"
    adapter._on_notification(
        "turn/completed",
        {"threadId": "t1", "turn": {"id": "turn-1", "status": "interrupted"}},
    )
    assert adapter._state.status == "interrupted"


# ---- approvals ----------------------------------------------------------
@pytest.mark.asyncio
async def test_approval_uses_session_permissions():
    adapter = _adapter(permissions={"read": True, "write": True, "terminal": True, "dangerous": False})
    adapter._thread_id = "t1"
    events: list = []
    adapter.set_event_handler(lambda event: events.append(event))

    result = await adapter.handle_server_request(
        "item/commandExecution/requestApproval", {"threadId": "t1", "command": "pytest", "itemId": "i1"}
    )
    assert result == {"decision": "accept"}
    assert events and events[-1].kind == "approval"
    assert events[-1].data["decision"] == "accept"

    denied = await _adapter().handle_server_request(
        "item/fileChange/requestApproval", {"threadId": "t1", "itemId": "i2"}
    )
    assert denied == {"decision": "decline"}


@pytest.mark.asyncio
async def test_user_input_is_answered_without_blocking():
    adapter = _adapter()
    result = await adapter.handle_server_request(
        "item/tool/requestUserInput",
        {"threadId": "t1", "questions": [{"id": "q1", "question": "选哪个？"}]},
    )
    assert "q1" in result["answers"]


# ---- routes -------------------------------------------------------------
def test_four_routes_are_declared():
    assert [route["id"] for route in AGENT_ROUTES] == ["pydantic_ai", "web_playwright", "codex", "a2a"]


def test_a2a_is_reserved_not_implemented():
    with pytest.raises(AdapterNotAvailable):
        create_adapter("a2a")


def test_account_normalization():
    info = normalize_account(
        {
            "account": {
                "type": "chatgpt",
                "email": "a@b.c",
                "planType": "plus",
                "workspaceName": "Team",
            },
            "requiresOpenaiAuth": True,
        }
    )
    assert info["email"] == "a@b.c"
    assert info["plan"] == "plus"
    assert info["requires_openai_auth"] is True


@pytest.mark.asyncio
async def test_pool_replaces_processes_after_login(monkeypatch):
    from agent_workbench.adapters import codex_app_server as transport

    created: list = []

    class FakeProcess:
        def __init__(self, config):
            self.config = config
            self.alive = True
            self.closed = False
            created.append(self)

        async def start(self):
            return None

        async def close(self):
            self.closed = True
            self.alive = False

    monkeypatch.setattr(transport, "CodexAppServerProcess", FakeProcess)
    pool = transport.CodexProcessPool()
    config = transport.CodexLaunchConfig(
        command="codex", home_mode="shared", codex_home=r"C:\home"
    )
    first = await pool.get(config)
    assert await pool.get(config) is first
    pool.invalidate()
    second = await pool.get(config)
    assert second is not first
    assert first.closed is True
    assert second.closed is False
