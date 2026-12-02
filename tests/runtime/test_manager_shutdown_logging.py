"""Regression tests for RuntimeManager.shutdown silent exception logging (P2).

Prove-It: before the fix, shutdown failures were silent (except Exception: pass);
after the fix each failure is logged at ERROR level with a redacted message.
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from agent_workbench.runtime.manager import RuntimeManager


def _make_manager() -> RuntimeManager:
    manager = RuntimeManager.__new__(RuntimeManager)
    manager._started = True
    manager.index_builder = MagicMock()
    manager.subscriptions = MagicMock()
    manager.signals = MagicMock()
    manager._watchdog_task = None
    manager.workers = {}
    return manager


@pytest.mark.asyncio
async def test_shutdown_logs_index_builder_failure(caplog):
    manager = _make_manager()
    manager.index_builder.close.side_effect = RuntimeError("index wal locked")
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.manager"):
        await manager.shutdown()
    assert any("index_builder.close" in r.message for r in caplog.records)
    assert manager._started is False


@pytest.mark.asyncio
async def test_shutdown_logs_codex_pool_failure(caplog, monkeypatch):
    manager = _make_manager()

    class _FakePool:
        async def close_all(self):
            raise OSError("codex app-server stuck")

    monkeypatch.setitem(
        __import__("sys").modules,
        "agent_workbench.adapters.codex_app_server",
        MagicMock(POOL=_FakePool()),
    )
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.manager"):
        await manager.shutdown()
    assert any("Codex app-server POOL" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_shutdown_logs_web_pool_failure(caplog, monkeypatch):
    manager = _make_manager()

    class _FakeWebPool:
        async def close_all(self):
            raise OSError("chromium exit 137")

    monkeypatch.setitem(
        __import__("sys").modules,
        "agent_workbench.adapters.web_agent",
        MagicMock(POOL=_FakeWebPool()),
    )
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.manager"):
        await manager.shutdown()
    assert any("Web POOL" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_shutdown_logs_file_index_failure(caplog, monkeypatch):
    manager = _make_manager()

    def _boom():
        raise RuntimeError("index handle leaked")

    monkeypatch.setitem(
        __import__("sys").modules,
        "agent_workbench.tools.file_index",
        MagicMock(close_all=_boom),
    )
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.manager"):
        await manager.shutdown()
    assert any("file_index.close_all" in r.message for r in caplog.records)
