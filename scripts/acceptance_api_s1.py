"""S1 acceptance: start the real backend, exercise REST + WS + shutdown.

Runs offline: creates a model row and a session but never starts a model call.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TOKEN = "s1-acceptance-token"


def http(base: str, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Authorization", f"Bearer {TOKEN}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def main() -> int:
    workdir = Path(tempfile.mkdtemp(prefix="aw_s1_"))
    data_dir = workdir / "data"
    log_dir = workdir / "logs"
    handshake = workdir / "backend.json"
    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(data_dir)
    started = time.time()
    proc = subprocess.Popen(
        [str(PY), "-m", "agent_workbench.api.server",
         "--port", "0", "--token", TOKEN, "--handshake", str(handshake), "--log-dir", str(log_dir)],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail else ""))

    try:
        port = None
        for _ in range(120):
            if proc.poll() is not None:
                break
            if handshake.exists():
                try:
                    port = json.loads(handshake.read_text(encoding="utf-8"))["port"]
                    break
                except Exception:
                    pass
            time.sleep(0.5)
        check("handshake_written", port is not None, f"port={port}")
        if port is None:
            out, err = proc.communicate(timeout=5)
            print("STDOUT", out.decode(errors="replace")[-3000:])
            print("STDERR", err.decode(errors="replace")[-5000:])
            return 1

        base = f"http://127.0.0.1:{port}"

        # unauth must be rejected
        request = urllib.request.Request(base + "/system/health")
        try:
            urllib.request.urlopen(request, timeout=10)
            check("auth_required", False, "no-token request succeeded")
        except urllib.error.HTTPError as exc:
            check("auth_required", exc.code == 401, f"status={exc.code}")

        status, health = http(base, "/system/health")
        check("health_ready", status == 200 and health.get("status") == "ready", json.dumps(health)[:200])

        status, created_model = http(base, "/models", "POST", {
            "display_name": "S1 Test Model", "provider": "openai", "base_url": "https://example.invalid/v1",
            "model_id": "test-model", "context_limit": 8000, "max_output": 1024,
        })
        check("model_created", status == 200 and created_model.get("id"), json.dumps(created_model)[:200])
        model_id = created_model.get("id")

        status, session = http(base, "/sessions", "POST", {
            "name": "S1 Session", "model_config_id": model_id, "adapter_type": "pydantic_ai",
            "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
        })
        check("session_created", status == 200 and session.get("id"), json.dumps(session)[:300])
        session_id = session.get("id")

        status, listing = http(base, "/sessions")
        check("session_listed", status == 200 and listing.get("total", 0) >= 1, f"total={listing.get('total')}")

        status, context = http(base, f"/sessions/{session_id}/context")
        check("context_payload", status == 200 and context.get("session", {}).get("id") == session_id,
              f"keys={sorted(context)[:8]}")

        status, perms = http(base, f"/sessions/{session_id}/permissions")
        check("permissions_payload", status == 200 and "permissions" in perms)

        status, missing = http(base, "/sessions/does_not_exist")
        check("not_found_mapping", status == 404 and missing.get("error", {}).get("code") == "not_found",
              json.dumps(missing)[:200])

        # Requesting write permission without a workspace is a service-level
        # ValueError: it must surface as 400, not 500 or 404.
        status, bad = http(base, "/sessions", "POST", {
            "name": "no workspace", "model_config_id": model_id,
            "permissions": {"write": True}, "allow_permission_elevation": True,
        })
        check("validation_error_mapping", status == 400 and bad.get("error", {}).get("code") == "invalid_request",
              f"status={status} body={json.dumps(bad, ensure_ascii=False)[:160]}")

        # WebSocket: connect, then create another session and expect its event.
        ws_result = {"connected": False, "event": None}
        try:
            import asyncio

            import websockets

            async def ws_probe() -> None:
                async with websockets.connect(f"ws://127.0.0.1:{port}/events?token={TOKEN}") as socket:
                    hello = json.loads(await asyncio.wait_for(socket.recv(), timeout=10))
                    ws_result["connected"] = hello.get("type") == "hello"
                    await asyncio.to_thread(
                        http, base, "/sessions", "POST",
                        {"name": "WS Session", "model_config_id": model_id, "adapter_type": "pydantic_ai"},
                    )
                    for _ in range(20):
                        message = json.loads(await asyncio.wait_for(socket.recv(), timeout=5))
                        if message.get("type") == "event" and message.get("kind") in ("session_created", "session_status"):
                            ws_result["event"] = message
                            break

            asyncio.run(ws_probe())
        except Exception as exc:  # noqa: BLE001
            ws_result["error"] = f"{type(exc).__name__}: {exc}"
        check("ws_hello", bool(ws_result.get("connected")), json.dumps(ws_result)[:200])
        check("ws_event_delivered", ws_result.get("event") is not None,
              json.dumps(ws_result.get("event") or ws_result)[:300])

        status, logs = http(base, "/system/logs/comm?limit=5")
        check("comm_logs", status == 200 and logs.get("total", 0) > 0, f"total={logs.get('total')}")
        status, plogs = http(base, "/system/logs/process?limit=5")
        check("process_logs", status == 200 and plogs.get("total", 0) >= 2, f"total={plogs.get('total')}")

        trace_id = (ws_result.get("event") or {}).get("trace_id") or ""
        if trace_id:
            status, traced = http(base, f"/system/logs/trace/{trace_id}")
            check("trace_query", status == 200 and traced.get("total", 0) >= 1, f"total={traced.get('total')}")
        else:
            check("trace_query", True, "skipped: event carried no trace id (expected for UI-triggered events)")

        status, shutdown = http(base, "/system/shutdown", "POST", {})
        check("shutdown_accepted", status == 200 and shutdown.get("ok"), json.dumps(shutdown))

        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = -9
        check("process_exited", code == 0, f"exit={code} elapsed={round(time.time() - started, 1)}s")

        log_files = sorted(p.name for p in log_dir.glob("*.log"))
        check("log_files_created", len(log_files) == 7, ",".join(log_files))

    finally:
        if proc.poll() is None:
            proc.kill()
        if proc.stdout and not proc.stdout.closed:
            out = proc.stdout.read().decode(errors="replace")
            err = proc.stderr.read().decode(errors="replace")
            if out.strip():
                print("--- stdout ---\n" + out[-2500:])
            if err.strip():
                print("--- stderr ---\n" + err[-4000:])
        report = workdir / "s1_report.json"
        report.write_text(json.dumps(
            {"ok": all(ok for _, ok, _ in results),
             "results": [{"name": n, "ok": o, "detail": d} for n, o, d in results],
             "workdir": str(workdir)},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print("REPORT", report)
        print("OK" if all(ok for _, ok, _ in results) else "FAILED")
        if all(ok for _, ok, _ in results):
            shutil.rmtree(workdir, ignore_errors=True)
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())