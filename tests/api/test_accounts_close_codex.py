"""Regression tests for close_codex_controller silent exception swallowing (P2).

Prove-It: before the fix, close() failures were silent; after the fix they
are logged at ERROR level and the controller is still reset to None.
"""
from __future__ import annotations

import logging
import sys
from unittest.mock import MagicMock

import pytest

from agent_workbench.api.routers import accounts as accounts_router


@pytest.fixture(autouse=True)
def _reset_controller():
    accounts_router._controller = None
    yield
    accounts_router._controller = None


def _install_controller(close_side_effect=None) -> MagicMock:
    controller = MagicMock()
    controller.close.side_effect = close_side_effect
    accounts_router._controller = controller
    return controller


def test_close_failure_is_logged_and_controller_reset():
    _install_controller(close_side_effect=RuntimeError("event loop stuck"))
    with pytest.MonkeyPatch.context() as mp:
        records: list[logging.LogRecord] = []
        mp.setattr(accounts_router.logger, "error", lambda msg, *a: records.append(msg))
        accounts_router.close_codex_controller()
    assert accounts_router._controller is None
    assert any("CodexAccountController.close" in m for m in records)


def test_close_success_resets_controller():
    controller = _install_controller()
    accounts_router.close_codex_controller()
    controller.close.assert_called_once_with()
    assert accounts_router._controller is None


def test_close_noop_when_controller_absent():
    accounts_router.close_codex_controller()
    accounts_router.close_codex_controller()
    assert accounts_router._controller is None
