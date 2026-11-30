from __future__ import annotations

import pytest

from agent_workbench.adapters.registry import AGENT_ROUTES
from agent_workbench.adapters.web_profiles import (
    PLATFORM_PRESETS,
    WebAccountStore,
    WebSessionStore,
)
from agent_workbench.mcp_client import LocalMCPClient


@pytest.fixture()
def store(tmp_path):
    return WebAccountStore(path=tmp_path / "accounts.json", root=tmp_path / "profiles")


def test_account_create_uses_isolated_directory(store):
    account = store.create(label="Admin", url="http://127.0.0.1:8080/")
    assert account.id == "admin"
    assert account.user_data_dir == str(store.root / "admin")
    assert (store.root / "admin").is_dir()
    assert store.get("admin").label == "Admin"


def test_account_names_are_sanitized_and_unique(store):
    first = store.create(label="运营 账号/一号", url="http://127.0.0.1:8080")
    assert "/" not in first.id and " " not in first.id
    with pytest.raises(ValueError):
        store.create(label="运营 账号/一号", url="http://127.0.0.1:8080")


def test_account_requires_http_url_and_known_platform(store):
    with pytest.raises(ValueError):
        store.create(label="x", url="127.0.0.1:8080")
    with pytest.raises(ValueError):
        store.create(label="x", url="http://a", platform="unknown")


def test_account_can_reuse_existing_directory(store):
    legacy = store.root / "legacy"
    legacy.mkdir(parents=True)
    account = store.create(
        label="另一个名字", url="http://127.0.0.1:8080", user_data_dir=str(legacy)
    )
    assert account.user_data_dir == str(legacy)
    assert "legacy" in store.existing_profile_dirs()


def test_account_delete_keeps_browser_data(store, tmp_path):
    account = store.create(label="keep", url="http://127.0.0.1:8080")
    assert store.delete(account.id) is True
    assert store.get(account.id) is None
    assert (store.root / "keep").is_dir()
    assert store.delete("missing") is False


def test_account_profile_carries_platform_selectors(store):
    account = store.create(label="p", url="http://127.0.0.1:8080")
    profile = account.to_web_profile()
    assert profile.url == "http://127.0.0.1:8080"
    assert profile.input_selector == PLATFORM_PRESETS["open-webui"]["selectors"]["input_selector"]
    assert profile.user_data_dir == account.user_data_dir


def test_session_binding_and_conversation_url(tmp_path):
    sessions = WebSessionStore(tmp_path / "sessions.json")
    sessions.bind("sess-1", "admin")
    sessions.set_conversation_url("sess-1", "http://127.0.0.1:8080/c/abc")
    record = sessions.get("sess-1")
    assert record["account_id"] == "admin"
    assert record["conversation_url"].endswith("/c/abc")
    sessions.clear("sess-1")
    assert sessions.get("sess-1") == {}


def test_web_route_is_available():
    route = next(r for r in AGENT_ROUTES if r["id"] == "web_playwright")
    assert route["available"] is True


def test_mcp_client_filters_tools_by_permissions():
    read_only = LocalMCPClient(".", permissions={"read": True})
    assert read_only._allowed_tools() == {"read_file", "list_dir"}

    writer = LocalMCPClient(".", permissions={"read": True, "write": True})
    assert writer._allowed_tools() == {"read_file", "list_dir", "write_file"}

    terminal = LocalMCPClient(".", permissions={"read": True, "terminal": True})
    assert "run_command" in terminal._allowed_tools()
    assert "write_file" not in terminal._allowed_tools()

    dangerous = LocalMCPClient(".", permissions={"dangerous": True})
    assert dangerous._allowed_tools() == {"read_file", "list_dir", "write_file", "run_command"}

    assert LocalMCPClient(".")._allowed_tools() is None
