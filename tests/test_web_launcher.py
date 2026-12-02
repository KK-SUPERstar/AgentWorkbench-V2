from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest

from agent_workbench import web


def test_validate_web_host_is_loopback_only() -> None:
    assert web.validate_web_host("127.0.0.1") == "127.0.0.1"
    assert web.validate_web_host("localhost") == "localhost"
    for host in ("0.0.0.0", "192.168.1.10", "::1", ""):
        with pytest.raises(ValueError):
            web.validate_web_host(host)


def test_port_available_detects_conflict() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert web.port_available("127.0.0.1", port) is False
    assert web.port_available("127.0.0.1", port) is True


def test_probe_existing_ignores_free_port() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    assert web.probe_existing("127.0.0.1", port) is None


def test_stop_background_refuses_handshake_without_live_backend(tmp_path: Path) -> None:
    handshake = tmp_path / "web-backend.json"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        free_port = listener.getsockname()[1]
    handshake.write_text(
        json.dumps({"pid": os.getpid(), "host": "127.0.0.1", "port": free_port}),
        encoding="utf-8",
    )
    assert web.stop_background(handshake) == 1
    assert handshake.is_file()


def test_stop_background_is_noop_without_handshake(tmp_path: Path) -> None:
    assert web.stop_background(tmp_path / "missing.json") == 0


def test_wait_ready_reports_early_exit() -> None:
    class DeadProcess:
        returncode = 7

        def poll(self) -> int:
            return 7

    ready, detail = web.wait_ready("127.0.0.1", 1, "token", timeout=0.2, process=DeadProcess())  # type: ignore[arg-type]
    assert ready is None
    assert "code 7" in detail
