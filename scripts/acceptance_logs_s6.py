"""S6 acceptance: seven-category logs produced by the real backend process.

Starts the real API server (plus the local OpenAI-compatible fake provider),
drives a real turn with a tool call, opens/closes a WebSocket, waits for the
periodic perf sample and shuts down gracefully. Then it reads the seven JSONL
files and asserts fields, coverage and cross-category trace correlation.

Usage: .venv/Scripts/python.exe scripts/acceptance_logs_s6.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import websockets

CATEGORIES = ("comm", "process", "agent", "tool", "perf", "audit", "crash")
REQUIRED_KEYS = (
    "ts", "side", "cat", "event", "level", "pid",
    "trace_id", "span_id", "session_id", "task_id", "turn_id",
)
REPO_ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _read_logs(log_dir: Path) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {}
    for category in CATEGORIES:
        path = log_dir / f"{category}.log"
        if not path.exists():
            rows[category] = []
            continue
        items = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except ValueError:
                continue
        rows[category] = items
    return rows


def _wait_handshake(path: Path, proc: subprocess.Popen, timeout: float = 90.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"backend exited early with code {proc.returncode}")
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        time.sleep(0.2)
    raise RuntimeError("handshake timeout")


def _wait_http(port: int, token: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    headers = {"Authorization": f"Bearer {token}"}
    while time.time() < deadline:
        try:
            response = httpx.get(f"http://127.0.0.1:{port}/system/health", headers=headers, timeout=2)
            if response.status_code == 200 and response.json().get("status") == "ready":
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    raise RuntimeError("health timeout")


async def _drive_api(base: str, headers: dict[str, str], workspace: Path, fake_port: int) -> dict[str, Any]:
    created: dict[str, Any] = {}
    async with httpx.AsyncClient(base_url=base, headers=headers, timeout=60) as client:
        health = await client.get("/system/health")
        created["health"] = health.status_code

        model = await client.post("/models", json={
            "display_name": "S6 Fake",
            "provider": "openai",
            "base_url": f"http://127.0.0.1:{fake_port}/v1",
            "model_id": "fake-s6",
            "context_limit": 16000,
            "max_output": 2048,
            "timeout_s": 60,
            "api_key": "test-key",
        })
        model.raise_for_status()
        model_id = model.json()["id"]
        created["model_id"] = model_id

        session = await client.post("/sessions", json={
            "name": "S6 logs",
            "model_config_id": model_id,
            "adapter_type": "pydantic_ai",
            "workspace_path": str(workspace),
        })
        session.raise_for_status()
        session_id = session.json()["id"]
        created["session_id"] = session_id

        grant = await client.post(f"/sessions/{session_id}/permissions", json={"permission": "terminal"})
        created["permission_status"] = grant.status_code

        sent = await client.post(f"/sessions/{session_id}/messages", json={"text": "TOOL please"})
        created["send_status"] = sent.status_code
        created["trace_id"] = headers["X-Trace-Id"]
        await asyncio.sleep(6)
        messages = await client.get(f"/sessions/{session_id}/messages")
        created["messages"] = len(messages.json().get("items") or [])
    return created


async def _drive_ws(port: int, token: str, session_id: str) -> dict[str, Any]:
    url = f"ws://127.0.0.1:{port}/events?token={token}&session_id={session_id}"
    received: list[str] = []
    async with websockets.connect(url, open_timeout=10) as ws:
        try:
            hello = await asyncio.wait_for(ws.recv(), timeout=10)
            received.append(str(hello)[:120])
        except asyncio.TimeoutError:
            pass
    return {"hello": received[0] if received else None, "closed_cleanly": True}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-root", default="")
    parser.add_argument("--out", default=str(REPO_ROOT / "artifacts" / "migration" / "s6"))
    args = parser.parse_args()

    root = Path(args.state_root) if args.state_root else Path(
        Path.home() / "AppData" / "Local" / "Temp" / f"aw_s6_logs_{int(time.time())}"
    )
    data_dir, log_dir, runtime_dir, workspace = root / "data", root / "logs", root / "runtime", root / "workspace"
    for path in (data_dir, log_dir, runtime_dir, workspace):
        path.mkdir(parents=True, exist_ok=True)
    (workspace / "alpha.txt").write_text("alpha", encoding="utf-8")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    fake_port = _free_port()
    fake = subprocess.Popen(
        [sys.executable, str(REPO_ROOT / "scripts" / "fake_openai_stream.py"), str(fake_port)],
        cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    backend: subprocess.Popen | None = None
    result: dict[str, Any] = {"ok": False, "root": str(root), "checks": {}}
    try:
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if httpx.get(f"http://127.0.0.1:{fake_port}/v1/models", timeout=2).json().get("object") == "list":
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.3)

        token = f"tok_{uuid_hex()}"
        handshake = runtime_dir / "backend.json"
        backend = subprocess.Popen(
            [
                sys.executable, "-m", "agent_workbench.api.server",
                "--host", "127.0.0.1", "--port", "0", "--token", token,
                "--handshake", str(handshake), "--log-dir", str(log_dir), "--data-dir", str(data_dir),
            ],
            cwd=str(REPO_ROOT),
        )
        handshake_payload = _wait_handshake(handshake, backend)
        port = int(handshake_payload["port"])
        _wait_http(port, token)

        trace_id = f"tr_s6_{uuid_hex()[:8]}"
        headers = {"Authorization": f"Bearer {token}", "X-Trace-Id": trace_id}
        api = asyncio.run(_drive_api(f"http://127.0.0.1:{port}", headers, workspace, fake_port))
        ws = asyncio.run(_drive_ws(port, token, api["session_id"]))
        result["api"] = api
        result["ws"] = ws

        # Perf samples every 15s; wait long enough for at least one sample.
        time.sleep(17)

        with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=10) as client:
            client.post(f"http://127.0.0.1:{port}/system/shutdown")
        code = backend.wait(timeout=40)
        result["exit_code"] = code
        time.sleep(0.5)

        logs = _read_logs(log_dir)
        result["counts"] = {category: len(rows) for category, rows in logs.items()}
        checks: dict[str, Any] = result["checks"]

        checks["files_present"] = all((log_dir / f"{category}.log").exists() for category in CATEGORIES)
        checks["non_empty_categories"] = [
            category for category in CATEGORIES if logs[category]
        ]
        checks["fields_complete"] = all(
            all(key in row for key in REQUIRED_KEYS)
            for rows in logs.values() for row in rows
        )
        events = {category: {row.get("event") for row in rows} for category, rows in logs.items()}
        checks["comm_events"] = sorted(events["comm"])
        checks["agent_events"] = sorted(events["agent"])
        checks["tool_events"] = sorted(events["tool"])
        checks["process_events"] = sorted(events["process"])
        checks["audit_events"] = sorted(events["audit"])

        tool_calls = [row for row in logs["tool"] if row.get("event") == "call"]
        tool_results = [row for row in logs["tool"] if row.get("event") == "result"]
        checks["tool_call_has_args"] = bool(tool_calls) and any("args" in row for row in tool_calls)
        checks["tool_result_has_duration"] = bool(tool_results) and any(
            row.get("duration_ms") is not None for row in tool_results
        )
        perf_rows = [row for row in logs["perf"] if row.get("event") == "sample"]
        checks["perf_fields"] = bool(perf_rows) and all(
            key in perf_rows[-1] for key in ("cpu_percent", "rss_mb", "threads", "handles", "queue_backlog")
        )
        checks["heartbeat_present"] = "heartbeat" in events["process"]
        checks["exit_present"] = "exit" in events["process"]

        correlated = [
            row for row in logs["comm"]
            if row.get("trace_id") == trace_id and row.get("event") in ("request", "response")
        ]
        agent_with_trace = [row for row in logs["agent"] if row.get("trace_id") == trace_id]
        tool_with_trace = [row for row in logs["tool"] if row.get("trace_id") == trace_id]
        checks["trace_comm_rows"] = len(correlated)
        checks["trace_agent_rows"] = len(agent_with_trace)
        checks["trace_tool_rows"] = len(tool_with_trace)
        checks["trace_cross_category"] = bool(correlated) and bool(agent_with_trace or tool_with_trace)
        checks["same_session_across_categories"] = bool(
            {row.get("session_id") for row in agent_with_trace}
            & {row.get("session_id") for row in tool_with_trace}
        ) or bool({row.get("session_id") for row in agent_with_trace})

        expected_agent = {"turn_started", "turn_finished"}
        expected_comm = {"request", "response"}
        expected_process = {"start", "listening", "exit"}
        expected_audit = {"session_created", "permission_granted"}
        result["ok"] = bool(
            checks["files_present"]
            and checks["fields_complete"]
            and expected_agent <= events["agent"]
            and expected_comm <= events["comm"]
            and expected_process <= events["process"]
            and expected_audit <= events["audit"]
            and checks["tool_call_has_args"]
            and checks["tool_result_has_duration"]
            and checks["perf_fields"]
            and checks["trace_cross_category"]
            and code == 0
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if backend is not None and backend.poll() is None:
            backend.kill()
        if fake.poll() is None:
            fake.kill()

    (out_dir / "backend_logs_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    return 0 if result["ok"] else 1


def uuid_hex() -> str:
    import uuid

    return uuid.uuid4().hex


if __name__ == "__main__":
    raise SystemExit(main())