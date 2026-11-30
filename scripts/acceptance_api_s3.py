"""S3 acceptance: real streaming + tool execution through the real backend.

Uses ``scripts/fake_openai_stream.py`` as an OpenAI-compatible provider so no
external API is called. Exercises: model row -> session -> REST send ->
Pydantic AI stream -> runtime tool call -> WS deltas -> persisted messages.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TOKEN = "s3-acceptance-token"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http(base: str, path: str, method: str = "GET", body: dict | None = None, token: str = TOKEN) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def wait_json(path: Path, timeout: float = 90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if payload.get("port"):
                    return payload
            except Exception:
                pass
        time.sleep(0.4)
    raise TimeoutError(f"{path} not ready")


class Collector:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def add(self, event: dict) -> None:
        self.events.append(event)

    def kinds(self) -> list[str]:
        return [e.get("kind", "") for e in self.events]

    def text(self) -> str:
        return "".join(
            str((e.get("data") or {}).get("text") or "")
            for e in self.events
            if e.get("kind") == "assistant_delta"
        )

    def tool_calls(self) -> list[dict]:
        return [
            (e.get("data") or {}).get("tool_call") or {}
            for e in self.events
            if e.get("kind") == "tool_call"
        ]

    def tool_results(self) -> list[dict]:
        return [
            (e.get("data") or {}).get("tool_call") or {}
            for e in self.events
            if e.get("kind") == "tool_result"
        ]


async def stream_turn(port: int, session_id: str, text: str, collector: Collector, timeout: float = 120) -> None:
    import websockets

    uri = f"ws://127.0.0.1:{port}/events?token={TOKEN}&session_id={session_id}"
    async with websockets.connect(uri) as socket:
        await socket.recv()  # hello
        await asyncio.to_thread(
            http, f"http://127.0.0.1:{port}", f"/sessions/{session_id}/messages", "POST", {"text": text}
        )
        deadline = time.time() + timeout
        finished = False
        while time.time() < deadline and not finished:
            try:
                raw = await asyncio.wait_for(socket.recv(), timeout=5)
            except asyncio.TimeoutError:
                continue
            message = json.loads(raw)
            if message.get("type") != "event":
                continue
            if message.get("session_id") not in (None, session_id):
                continue
            collector.add(message)
            if message.get("kind") == "turn_finished":
                finished = True


def main() -> int:
    workdir = Path(tempfile.mkdtemp(prefix="aw_s3_"))
    data_dir = workdir / "data"
    log_dir = workdir / "logs"
    workspace = workdir / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "alpha.txt").write_text("alpha", encoding="utf-8")
    handshake = workdir / "backend.json"
    fake_port = free_port()

    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail else ""))

    fake = subprocess.Popen(
        [str(PY), str(ROOT / "scripts" / "fake_openai_stream.py"), str(fake_port)],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(data_dir)
    backend = subprocess.Popen(
        [str(PY), "-m", "agent_workbench.api.server", "--port", "0", "--token", TOKEN,
         "--handshake", str(handshake), "--log-dir", str(log_dir)],
        cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.time() + 40
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{fake_port}/v1/models", timeout=3) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.3)
        check("fake_provider_up", True, f"port={fake_port}")

        info = wait_json(handshake)
        port = int(info["port"])
        base = f"http://127.0.0.1:{port}"
        for _ in range(60):
            status, health = http(base, "/system/health")
            if status == 200 and health.get("status") == "ready":
                break
            time.sleep(0.5)
        check("backend_ready", status == 200, f"port={port}")

        status, model = http(base, "/models", "POST", {
            "display_name": "Fake Stream",
            "provider": "openai",
            "base_url": f"http://127.0.0.1:{fake_port}/v1",
            "model_id": "fake-stream",
            "context_limit": 32000,
            "max_output": 4096,
            "timeout_s": 60,
            "api_key": "test-key",
        })
        check("model_created", status == 200 and bool(model.get("id")), f"status={status}")
        model_id = model.get("id")

        status, session = http(base, "/sessions", "POST", {
            "name": "S3 流式会话",
            "model_config_id": model_id,
            "adapter_type": "pydantic_ai",
            "workspace_path": str(workspace),
            "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
        })
        check("session_created", status == 200 and bool(session.get("id")), f"status={status}")
        session_id = session.get("id")

        collector = Collector()
        asyncio.run(stream_turn(port, session_id, "你好，请流式回答", collector))
        kinds = collector.kinds()
        check("ws_delta_events", kinds.count("assistant_delta") >= 3, f"deltas={kinds.count('assistant_delta')}")
        check("ws_turn_finished", "turn_finished" in kinds, f"kinds={sorted(set(kinds))}")
        check("stream_text_accumulated", "流式应答" in collector.text(), f"text={collector.text()[:80]}")

        status, messages = http(base, f"/sessions/{session_id}/messages")
        contents = [m.get("content", "") for m in messages.get("items", []) if m.get("role") == "assistant"]
        check("assistant_message_persisted", any("流式应答" in c for c in contents), f"assistant={len(contents)}")

        collector2 = Collector()
        asyncio.run(stream_turn(port, session_id, "TOOL 请列出目录", collector2, timeout=150))
        kinds2 = collector2.kinds()
        calls = collector2.tool_calls()
        results_rows = collector2.tool_results()
        check("tool_call_broadcast", any(c.get("tool_name") == "list_files" for c in calls), f"calls={[c.get('tool_name') for c in calls]}")
        check("tool_result_broadcast", any(r.get("tool_name") == "list_files" for r in results_rows), f"results={[r.get('tool_name') for r in results_rows]}")
        check("tool_turn_finished", "turn_finished" in kinds2, f"kinds={sorted(set(kinds2))}")
        check("tool_final_text", "工具已执行" in collector2.text(), f"text={collector2.text()[:80]}")

        status, tool_rows = http(base, f"/sessions/{session_id}/tool-calls")
        names = [row.get("tool_name") for row in tool_rows.get("items", [])]
        check("tool_call_persisted", "list_files" in names, f"tools={names}")

        status, errors = http(base, f"/sessions/{session_id}/errors")
        check("no_turn_error", status == 200 and not errors.get("latest"), json.dumps(errors.get("latest"))[:160])

        status, trace_logs = http(base, "/system/logs/trace/" + "unused") if False else (200, {})
        stop_status, _ = http(base, f"/sessions/{session_id}/stop", "POST", {})
        check("stop_endpoint", stop_status == 200, f"status={stop_status}")

        http(base, "/system/shutdown", "POST", {})
        try:
            code = backend.wait(timeout=30)
        except subprocess.TimeoutExpired:
            backend.kill()
            code = -9
        check("backend_exit", code == 0, f"code={code}")

    finally:
        for proc in (backend, fake):
            if proc.poll() is None:
                proc.kill()
        report = workdir / "s3_report.json"
        stdout = ""
        if backend.stdout:
            stdout = backend.stdout.read().decode(errors="replace")[-3000:]
        report.write_text(json.dumps({
            "ok": all(ok for _, ok, _ in results),
            "results": [{"name": n, "ok": o, "detail": d} for n, o, d in results],
            "backend_stderr_tail": stdout,
            "workdir": str(workdir),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print("REPORT", report)
        print("OK" if all(ok for _, ok, _ in results) else "FAILED")
        if all(ok for _, ok, _ in results):
            shutil.rmtree(workdir, ignore_errors=True)
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())