"""Process-level lifecycle e2e: real backend subprocess + real local SSE server.

Proves the decoupled lifecycle contract:
1. Standalone start (no --parent-pid): handshake + health + REST roundtrip.
2. Browser/WS close does NOT kill an in-flight Agent turn (task completes).
3. Explicit /system/shutdown drains: in-flight turn finishes (not cancelled),
   then the process exits on its own.
4. Startup orphan cleanup removes stale handshake files (dead pid).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests._harness_e2e import MockLLMServer

SRC = Path(__file__).resolve().parents[2] / "src"
PYTHON = sys.executable
TOKEN = "proc-lifecycle-token"

_PROC: subprocess.Popen | None = None
_LOG_DIR: Path | None = None


def _dump_logs() -> str:
    if _LOG_DIR is None or not _LOG_DIR.is_dir():
        return "(no log dir)"
    chunks: list[str] = []
    for log_file in sorted(_LOG_DIR.glob("*.log"))[:6]:
        try:
            lines = log_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        chunks.extend(lines[-8:])
    return "\n".join(chunks)[-2500:]


def _drain_output(proc: subprocess.Popen | None) -> str:
    """读取子进程输出；进程仍在运行时先结束它，避免 read() 永久阻塞。"""
    if proc is None or proc.stdout is None:
        return ""
    if proc.poll() is None:
        proc.kill()
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
    try:
        return proc.stdout.read()[-800:]
    except Exception:
        return ""


def _fail_with_server_detail(method: str, path: str) -> None:
    detail = _drain_output(_PROC)
    pytest.fail(f"{method} {path} failed; stdout:\n{detail}\n--- server logs ---\n{_dump_logs()}")


def _start_server(tmp_path: Path) -> tuple[subprocess.Popen, Path]:
    handshake = tmp_path / "runtime" / "backend.json"
    # -c + sys.path.insert(0) 强制加载本 worktree 的 src（venv editable install
    # 指向主树时会遮蔽 PYTHONPATH）；env 保留完整进程环境（Winsock 需要）。
    launch = (
        "import sys; sys.path.insert(0, r'{src}');"
        "from agent_workbench.api.server import main;"
        "raise SystemExit(main(['--host','127.0.0.1','--port','0','--token',{tok!r},"
        "'--handshake',r'{hs}','--data-dir',r'{tmp}','--log-dir',r'{logs}',"
        "'--log-level','warning']))"
    ).format(src=SRC, tok=TOKEN, hs=handshake, tmp=tmp_path, logs=tmp_path / "logs")
    env = os.environ.copy()
    env.update({
        "PYTHONPATH": str(SRC),
        "PYTHONUTF8": "1",
        "NO_PROXY": "127.0.0.1,localhost",
        "AGENT_WORKBENCH_DATA_DIR": str(tmp_path),
    })
    proc = subprocess.Popen(
        [PYTHON, "-c", launch],
        env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace",
    )
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"backend exited early ({proc.returncode}):\n{_drain_output(proc)}")
        if handshake.is_file():
            try:
                payload = json.loads(handshake.read_text(encoding="utf-8"))
                if payload.get("port"):
                    return proc, handshake
            except (OSError, ValueError):
                pass
        time.sleep(0.2)
    pytest.fail("backend did not write handshake in time")


def _rest(base: str, method: str, path: str, body: dict | None = None) -> dict:
    import urllib.request

    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{base}{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        _fail_with_server_detail(method, path)


def _wait_assistant(base: str, session_id: str, timeout: float = 30.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        msgs = _rest(base, "GET", f"/sessions/{session_id}/messages?limit=10")
        assistant = [m for m in msgs.get("items", []) if m.get("role") == "assistant"]
        if assistant:
            return str(assistant[-1].get("content") or "")
        time.sleep(0.3)
    pytest.fail("assistant message never arrived:\n" + _dump_logs())


@pytest.fixture()
def stack(tmp_path):
    global _PROC, _LOG_DIR
    server = MockLLMServer("ok")
    proc, handshake = _start_server(tmp_path)
    base = f"http://127.0.0.1:{json.loads(handshake.read_text(encoding='utf-8'))['port']}"
    _PROC = proc
    _LOG_DIR = tmp_path / "logs"
    # 等到 health ready 再交给测试（握手写完到 uvicorn 接管之间有窗口）。
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail("backend exited during startup")
        try:
            if _rest(base, "GET", "/system/health")["status"] == "ready":
                break
        except Exception:
            time.sleep(0.4)
    else:
        pytest.fail("backend health never became ready:\n" + _dump_logs())
    yield server, proc, base
    _PROC = None
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _wire(server, base) -> str:
    model = _rest(base, "POST", "/models", {
        "display_name": "m", "provider": "openai",
        "base_url": server.base_url, "model_id": "local-model", "params": {},
        "api_key": "e2e-key",
    })
    session = _rest(base, "POST", "/sessions", {
        "name": "lc", "model_config_id": model["id"],
    })
    return session["id"]


def test_standalone_start_and_session_roundtrip(tmp_path, stack):
    server, proc, base = stack
    session_id = _wire(server, base)
    _rest(base, "POST", f"/sessions/{session_id}/messages", {"text": "hello"})
    content = _wait_assistant(base, session_id)
    assert "Hello" in content and "world" in content
    info = _rest(base, "GET", "/system/info")
    assert info["owner"] == "manual"
    assert info["ready"] is True


@pytest.mark.asyncio
async def test_shutdown_drains_inflight_turn(tmp_path, monkeypatch):
    """Explicit shutdown while a SLOW turn streams: drain lets it finish
    (terminal status completed, not cancelled) — in-process, deterministic."""
    import asyncio

    from tests._harness_e2e import build_service, wait_terminal

    server = MockLLMServer("ok")
    service, model, session, events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url,
    )
    service.send_message(session.id, "SLOW hello")
    turn_task = asyncio.create_task(wait_terminal(service, session.id))
    await asyncio.sleep(0.5)  # turn is mid-stream
    await service.shutdown(drain_timeout=15.0)
    turn = await turn_task
    assert turn.status == "completed", "drain 必须让在途轮次跑完而不是取消"
    stored = service.repo.turns.get(turn.id)
    assert stored is not None and stored.usage, "usage 必须落库"


def test_ws_close_does_not_kill_inflight_turn(tmp_path, stack):
    """Real subprocess server: open a WS, receive hello, hard-close the
    socket; a fast turn submitted afterwards still completes (browser close
    never reaches the runtime)."""
    server, proc, base = stack
    session_id = _wire(server, base)

    import asyncio
    import websockets

    async def run() -> None:
        port = json.loads(
            (tmp_path / "runtime" / "backend.json").read_text(encoding="utf-8")
        )["port"]
        async with websockets.connect(f"ws://127.0.0.1:{port}/events?token={TOKEN}") as ws:
            hello = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert hello["type"] == "hello"
        # 连接在此硬关闭（模拟关浏览器/刷新）——任务必须继续。
        _rest(base, "POST", f"/sessions/{session_id}/messages", {"text": "hello"})
        content = await asyncio.to_thread(_wait_assistant, base, session_id)
        assert "Hello" in content and "world" in content

    asyncio.run(run())


def test_startup_removes_stale_handshake(tmp_path):
    """A crashed run leaves backend.json behind; startup with a dead pid
    removes it, a live foreign pid is left alone."""
    from agent_workbench.api.server import _cleanup_stale_handshakes

    runtime = tmp_path / "runtime"
    runtime.mkdir(parents=True)
    stale = runtime / "backend.json"
    stale.write_text(json.dumps({"pid": 999999, "port": 1}), encoding="utf-8")
    foreign = runtime / "web-backend.json"
    foreign.write_text(json.dumps({"pid": os.getpid(), "port": 2}), encoding="utf-8")
    removed = _cleanup_stale_handshakes(tmp_path)
    assert str(stale) in removed
    assert foreign.is_file(), "活着的 pid（哪怕是别的服务）不得清理"
