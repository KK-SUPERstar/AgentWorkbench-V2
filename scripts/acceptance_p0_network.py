"""P0 acceptance: real DNS/TLS/response-loss failures and network recovery.

Faults are injected at the socket/network layer while the application still
uses the real DeepSeek model for recovery turns:

1. DNS: base_url points at a `.invalid` host.
2. TLS: a local TCP listener accepts the ClientHello and closes during the
   handshake (`https://127.0.0.1:<port>`).
3. Response lost: a local HTTP listener reads the complete request body and
   closes without sending any response.

After each fault the same session is switched back to the real endpoint and
must answer with a token remembered before the fault, proving durable
conversation context across model endpoint changes and failed turns.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p0_network"
OUT = ROOT / "artifacts" / "acceptance" / "p0_network.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"
TOKEN = "NET-CTX-7319"


async def _tls_break_server() -> tuple[asyncio.AbstractServer, int]:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.read(4096)
        except Exception:
            pass
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, int(server.sockets[0].getsockname()[1])


async def _response_drop_server() -> tuple[asyncio.AbstractServer, int]:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header = await reader.readuntil(b"\r\n\r\n")
            length = 0
            for line in header.split(b"\r\n"):
                if line.lower().startswith(b"content-length:"):
                    length = int(line.split(b":", 1)[1].strip())
                    break
            if length:
                await reader.readexactly(length)
            else:
                await reader.read(65536)
        except Exception:
            pass
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, int(server.sockets[0].getsockname()[1])


async def _wait_turn(service, session_id: str, after_count: int, timeout: float = 45.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY seq", (session_id,)
        )
        if len(rows) > after_count:
            turn = rows[-1]
            if turn["status"] in ("completed", "failed", "cancelled", "interrupted"):
                return dict(turn)
        await asyncio.sleep(0.25)
    return None


async def _send_and_wait(service, session_id: str, text: str, timeout: float = 45.0):
    before = len(service.repo.db.query("SELECT id FROM turns WHERE session_id=?", (session_id,)))
    service.send_message(session_id, text)
    turn = await _wait_turn(service, session_id, before, timeout)
    messages = service.repo.db.query(
        "SELECT role, content FROM messages WHERE session_id=? ORDER BY rowid", (session_id,)
    )
    assistant = [m["content"] for m in messages if m["role"] == "assistant"]
    return turn, assistant[-1] if assistant else ""


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA / "state")
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    real_base = provider["base"]
    service = AppService.create()
    await service.start()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P0 Network", provider="deepseek",
        base_url=real_base, model_id=provider["model"],
        context_limit=128_000, max_output=64, timeout_s=20,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    session = service.create_session(
        name="P0-Network", model_config_id=model.id,
        permissions={"terminal": False, "write": False},
    )

    def set_base(base_url: str) -> None:
        config = service.get_model(model.id)
        assert config is not None
        config.base_url = base_url
        service.save_model(config)

    results: list[dict] = []
    turns_before = 0

    # Establish real context before any fault.
    turn, answer = await _send_and_wait(
        service, session.id,
        f"Remember this exact code: {TOKEN}. Reply exactly REMEMBERED.",
    )
    results.append({
        "phase": "baseline", "turn": turn, "assistant": answer,
        "ok": turn is not None and turn["status"] == "completed" and "REMEMBERED" in answer,
    })

    # DNS failure.
    set_base("http://agent-workbench-nonexistent.invalid")
    fault_turn, fault_answer = await _send_and_wait(
        service, session.id, "DNS probe. Reply with DNS.", timeout=30
    )
    results.append({
        "phase": "dns_failure", "base_url": "http://agent-workbench-nonexistent.invalid",
        "turn": fault_turn, "assistant": fault_answer,
        "ok": fault_turn is not None and fault_turn["status"] == "failed",
    })
    set_base(real_base)
    recover_turn, recover_answer = await _send_and_wait(
        service, session.id, "What exact code did I ask you to remember? Reply only the code."
    )
    results.append({
        "phase": "dns_recovery", "turn": recover_turn, "assistant": recover_answer,
        "ok": recover_turn is not None and recover_turn["status"] == "completed" and TOKEN in recover_answer,
    })

    # TLS handshake interruption.
    tls_server, tls_port = await _tls_break_server()
    set_base(f"https://127.0.0.1:{tls_port}")
    fault_turn, fault_answer = await _send_and_wait(
        service, session.id, "TLS probe. Reply with TLS.", timeout=30
    )
    results.append({
        "phase": "tls_interruption", "base_url": f"https://127.0.0.1:{tls_port}",
        "turn": fault_turn, "assistant": fault_answer,
        "ok": fault_turn is not None and fault_turn["status"] == "failed",
    })
    tls_server.close()
    await tls_server.wait_closed()
    set_base(real_base)
    recover_turn, recover_answer = await _send_and_wait(
        service, session.id, "What exact code did I ask you to remember? Reply only the code."
    )
    results.append({
        "phase": "tls_recovery", "turn": recover_turn, "assistant": recover_answer,
        "ok": recover_turn is not None and recover_turn["status"] == "completed" and TOKEN in recover_answer,
    })

    # Request sent, response lost.
    drop_server, drop_port = await _response_drop_server()
    set_base(f"http://127.0.0.1:{drop_port}")
    fault_turn, fault_answer = await _send_and_wait(
        service, session.id, "LOST-RESPONSE probe. Reply with LOST.", timeout=30
    )
    results.append({
        "phase": "response_lost", "base_url": f"http://127.0.0.1:{drop_port}",
        "turn": fault_turn, "assistant": fault_answer,
        "ok": fault_turn is not None and fault_turn["status"] == "failed",
    })
    drop_server.close()
    await drop_server.wait_closed()
    set_base(real_base)
    recover_turn, recover_answer = await _send_and_wait(
        service, session.id, "What exact code did I ask you to remember? Reply only the code."
    )
    results.append({
        "phase": "response_lost_recovery", "turn": recover_turn, "assistant": recover_answer,
        "ok": recover_turn is not None and recover_turn["status"] == "completed" and TOKEN in recover_answer,
    })

    ok = all(item["ok"] for item in results)
    payload = {
        "ok": ok,
        "session_id": session.id,
        "model_id": model.id,
        "token": TOKEN,
        "fault_results": results,
        "final_model_base_url": service.get_model(model.id).base_url,
        "turn_count": len(service.repo.db.query("SELECT id FROM turns WHERE session_id=?", (session.id,))),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
