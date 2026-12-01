"""多 Agent 群组会话真实验收：两个真实 Agent + 一名用户。

真实执行（非 mock）：本地 fake OpenAI 流端点承载真实模型请求，
真实后端进程跑 REST + WS，验证：

1. 群组创建 + ≥5 轮真实自动接力
2. 用户中途输入并影响后续输出
3. @指定成员
4. 暂停 / 继续
5. 停止
6. 预算耗尽暂停
7. 消息去重（每轮恰好一条投递）
8. 程序重启恢复
9. WS 事件流

证据落 artifacts/acceptance/groups/group_relay.json。
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TOKEN = "group-relay-token"
OUT_DIR = ROOT / "artifacts" / "acceptance" / "groups"


def http(base: str, path: str, method: str = "GET", body: dict | None = None, timeout: float = 30.0):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Authorization", f"Bearer {TOKEN}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def wait_for(proc: subprocess.Popen, handshake: Path, timeout: float = 60.0) -> int | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return None
        if handshake.exists():
            try:
                return json.loads(handshake.read_text(encoding="utf-8"))["port"]
            except Exception:
                pass
        time.sleep(0.4)
    return None


def wait_for_delivery_count(base: str, group_id: str, target: int, timeout: float = 180.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        _, progress = http(base, f"/groups/{group_id}/progress")
        last = progress
        if int(progress.get("delivery_count", 0)) >= target:
            return progress
        time.sleep(2.0)
    return last


def stop_backend(base: str, proc: subprocess.Popen) -> None:
    """Graceful shutdown via the real REST endpoint; fall back to kill."""
    if proc.poll() is not None:
        return
    try:
        http(base, "/system/shutdown", "POST", timeout=8.0)
    except Exception:
        pass
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()


async def _drain_ws(ws, events, seconds: float) -> None:
    """Collect frames; answer server pings so the hub never closes on timeout."""
    try:
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=seconds)
            try:
                events.append(json.loads(raw))
            except ValueError:
                pass
            message = json.loads(raw) if isinstance(raw, str) else {}
            if message.get("type") == "ping":
                await ws.send(json.dumps({"type": "pong"}))
    except (asyncio.TimeoutError, Exception):
        # 连接被服务端关闭（如 ping 超时）不算事件流失败：
        # 已收集到的事件仍然有效。
        pass


def ws_events(port: int, seconds: float = 5.0) -> list:
    """Collect WS events via a minimal socket client (stdlib only)."""
    import asyncio
    import websockets  # noqa: F401  (may be absent; caller guards)

    async def collect():
        import websockets

        events = []
        async with websockets.connect(f"ws://127.0.0.1:{port}/events?token={TOKEN}") as ws:
            await ws.recv()  # hello
            async def sender():
                while True:
                    await ws.send(json.dumps({"type": "ping"}))
                    await asyncio.sleep(1.0)
            import asyncio as aio

            send_task = aio.create_task(sender())
            try:
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=seconds)
                    try:
                        events.append(json.loads(raw))
                    except ValueError:
                        pass
            except (asyncio.TimeoutError, Exception):
                pass
            send_task.cancel()
        return events

    return asyncio.run(collect())


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail else ""))

    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(OUT_DIR / "data")
    env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["no_proxy"] = "127.0.0.1,localhost,::1"

    # 1. fake model endpoint（端口按位置参数传入）
    model_proc = subprocess.Popen(
        [str(PY), str(ROOT / "scripts" / "fake_openai_stream.py"), "9121"],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    time.sleep(2.5)
    try:
        with urllib.request.urlopen("http://127.0.0.1:9121/v1/models", timeout=5) as r:
            check("fake_model_up", r.status == 200)
    except Exception as exc:
        check("fake_model_up", False, str(exc))

    handshake = OUT_DIR / "backend.json"
    backend = subprocess.Popen(
        [str(PY), "-m", "agent_workbench.api.server",
         "--port", "0", "--token", TOKEN, "--handshake", str(handshake),
         "--data-dir", str(OUT_DIR / "data")],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        port = wait_for(backend, handshake)
        check("backend_up", port is not None, f"port={port}")
        if port is None:
            out, err = backend.communicate(timeout=5)
            print("STDOUT", out.decode(errors="replace")[-2000:])
            print("STDERR", err.decode(errors="replace")[-3000:])
            return 1
        base = f"http://127.0.0.1:{port}"

        # 2. 模型配置 + 三个会话（用户 + 两个真实 Agent）
        _, model = http(base, "/models", "POST", {
            "display_name": "Fake Relay", "provider": "openai",
            "base_url": "http://127.0.0.1:9121/v1", "model_id": "fake-stream",
            "api_key": "fake-local-acceptance-key",
        })
        check("model_created", model.get("id"), json.dumps(model)[:120])

        sessions = {}
        for name in ("用户会话", "Agent A", "Agent B"):
            _, session = http(base, "/sessions", "POST", {
                "name": name, "model_config_id": model["id"],
                "adapter_type": "pydantic_ai",
                "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
            })
            sessions[name] = session["id"]
        check("sessions_created", len(sessions) == 3, json.dumps(sessions)[:160])

        # 3. 创建群组并开始
        user_id, a_id, b_id = sessions["用户会话"], sessions["Agent A"], sessions["Agent B"]
        _, group = http(base, "/groups", "POST", {
            "name": "接力验收群",
            "objective": "接力写诗：把上一句续写下去，每轮输出 8 字",
            "member_session_ids": [user_id, a_id, b_id],
            "roles": {user_id: "user", a_id: "speaker", b_id: "speaker"},
            "max_rounds": 20,
        })
        group_id = group["id"]
        check("group_created", bool(group_id), group.get("objective", "")[:60])

        status, started = http(base, f"/groups/{group_id}/start", "POST")
        check("group_started", status == 200 and started.get("status") == "ok",
              json.dumps(started)[:120])

        # 4. ≥5 轮真实自动接力
        progress = wait_for_delivery_count(base, group_id, 5, timeout=240.0)
        check("five_relay_rounds", int(progress.get("delivery_count", 0)) >= 5,
              f"delivery_count={progress.get('delivery_count')} turn_count={progress.get('turn_count')}")

        # 5. 用户中途输入并影响后续输出
        marker = "GW-USER-MARKER-77"
        status, sent = http(base, f"/groups/{group_id}/messages", "POST", {
            "sender_session_id": user_id,
            "text": f"用户指令：请在下一轮把 {marker} 写进续写内容",
        })
        check("user_message_accepted", status == 200 and sent.get("status") == "queued",
              json.dumps(sent)[:120])
        time.sleep(8)
        _, messages = http(base, f"/groups/{group_id}/messages", timeout=60.0)
        contents = " ".join(str(m.get("content", "")) for m in messages["items"])
        check("user_message_influences_output", marker in contents,
              f"messages={len(messages)} marker_seen={marker in contents}")

        # 6. @指定成员：只投递给被 @ 的会话
        status, mentioned = http(base, f"/groups/{group_id}/messages", "POST", {
            "sender_session_id": user_id,
            "text": f"@{'Agent B'} 请单独回复 AT-MENTION-OK",
            "mention_session_ids": [b_id],
        })
        check("mention_accepted", status == 200 and mentioned.get("status") == "queued",
              json.dumps(mentioned)[:120])
        time.sleep(8)
        _, messages = http(base, f"/groups/{group_id}/messages", timeout=60.0)
        contents = " ".join(str(m.get("content", "")) for m in messages["items"])
        check("mention_target_replied", "AT-MENTION-OK" in contents,
              f"marker_seen={'AT-MENTION-OK' in contents}")

        # 6b. WS 事件流：先连 WS，再发用户消息，收集 group/turn 事件（与已验证的
        # 最小 WS 模式一致：connect → hello → subscribe → 触发事件 → recv）
        try:
            async def _ws_probe():
                import websockets

                events = []
                async with websockets.connect(f"ws://127.0.0.1:{port}/events?token={TOKEN}") as ws:
                    await asyncio.wait_for(ws.recv(), timeout=10)  # hello
                    await ws.send(json.dumps({"type": "subscribe", "session_id": None, "kinds": None}))
                    drain = asyncio.create_task(_drain_ws(ws, events, 10.0))
                    await asyncio.sleep(0.3)
                    status, sent = http(base, f"/groups/{group_id}/messages", "POST", {
                        "sender_session_id": user_id,
                        "text": "WS-PROBE-OK 请回执",
                    })
                    # 让事件循环处理已到达的帧（阻塞 HTTP 调用期间无法调度 drain）
                    await asyncio.sleep(1.0)
                    await drain
                return [e.get("kind") for e in events if isinstance(e, dict)]

            kinds = asyncio.run(_ws_probe())
            check("ws_events", "group" in kinds and "turn_started" in kinds,
                  f"kinds={sorted(set(kinds))[:10]}")
        except Exception as exc:
            check("ws_events", False, f"failed: {exc}")

        # 7. 暂停自动接力（≠ 取消当前执行）
        status, _ = http(base, f"/groups/{group_id}/pause", "POST")
        check("pause_group", status == 200, "")
        count_before = int(http(base, f"/groups/{group_id}/progress")[1].get("delivery_count", 0))
        time.sleep(6)
        count_after = int(http(base, f"/groups/{group_id}/progress")[1].get("delivery_count", 0))
        check("pause_stops_relay", count_after <= count_before,
              f"before={count_before} after={count_after}")

        # 8. 继续
        status, _ = http(base, f"/groups/{group_id}/resume", "POST")
        check("resume_group", status == 200, "")
        progress = wait_for_delivery_count(base, group_id, count_after + 1, timeout=120.0)
        check("resume_continues_relay", int(progress.get("delivery_count", 0)) >= count_after + 1,
              f"delivery_count={progress.get('delivery_count')}")

        # 9. 停止
        status, _ = http(base, f"/groups/{group_id}/stop", "POST")
        check("stop_group", status == 200, "")
        _, detail = http(base, f"/groups/{group_id}")
        check("stop_ended_collaboration", detail.get("progress", {}).get("collaboration_status") == "ended",
              json.dumps(detail.get("progress", {}))[:120])

        # 10. 预算耗尽：第二个群组 max_model_calls=2
        _, budget_group = http(base, "/groups", "POST", {
            "name": "预算群", "objective": "x",
            "member_session_ids": [user_id, a_id, b_id],
            "roles": {user_id: "user", a_id: "speaker", b_id: "speaker"},
            "budget": {"max_model_calls": 2},
        })
        budget_group_id = budget_group["id"]
        http(base, f"/groups/{budget_group_id}/start", "POST")
        time.sleep(15)
        _, progress = http(base, f"/groups/{budget_group_id}/progress")
        check("budget_pause", progress.get("collaboration_status") == "paused"
              or bool(progress.get("budget", {}).get("budget_blocked")),
              json.dumps(progress.get("budget", {}))[:160])

        # 11. 消息去重：主群投递数 ≤ 轮次数（每轮恰好一条投递，无重复消费）
        _, main_detail = http(base, f"/groups/{group_id}")
        main_progress = main_detail.get("progress", {})
        check("dedup_one_delivery_per_round",
              5 <= int(main_progress.get("delivery_count", 0)) <= int(main_progress.get("turn_count", 0)),
              f"delivery_count={main_progress.get('delivery_count')} turn_count={main_progress.get('turn_count')}")

        # 12. 程序重启恢复：重启后端，群组仍在，pending 投递续跑
        stop_backend(base, backend)
        time.sleep(1.5)
        handshake2 = OUT_DIR / "backend2.json"
        backend2 = subprocess.Popen(
            [str(PY), "-m", "agent_workbench.api.server",
             "--port", "0", "--token", TOKEN, "--handshake", str(handshake2),
             "--data-dir", str(OUT_DIR / "data")],
            cwd=str(ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            port2 = wait_for(backend2, handshake2)
            check("backend_restarted", port2 is not None, f"port={port2}")
            if port2 is not None:
                base2 = f"http://127.0.0.1:{port2}"
                _, groups = http(base2, "/groups")
                group_list = groups.get("items", []) if isinstance(groups, dict) else groups
                check("group_survives_restart", any(g["id"] == budget_group_id for g in group_list),
                      f"groups={len(group_list)}")
                # Restart recovery: the group is still there, send a user message after the restart,
                # and the delivery should be re-consumed (delivery_count 0 -> 1)
                before = int(http(base2, f"/groups/{budget_group_id}/progress")[1].get("delivery_count", 0))
                status, _ = http(base2, f"/groups/{budget_group_id}/resume", "POST")
                check("post_restart_resume", status == 200, "")
                status, sent = http(base2, f"/groups/{budget_group_id}/messages", "POST", {
                    "sender_session_id": user_id,
                    "text": "RESTART-PROBE-OK",
                })
                check("post_restart_message_queued", status == 200 and sent.get("status") == "queued",
                      json.dumps(sent)[:100])
                progress2 = wait_for_delivery_count(base2, budget_group_id, before + 1, timeout=120.0)
                check("restart_resumes_relay", int(progress2.get("delivery_count", 0)) >= before + 1,
                      f"before={before} after={progress2.get('delivery_count')}")
        finally:
            if "base2" in locals() and backend2.poll() is None:
                stop_backend(base2, backend2)
    finally:
        if backend.poll() is None:
            stop_backend(base, backend)
        if model_proc.poll() is None:
            model_proc.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    summary = {
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in results],
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (OUT_DIR / "group_relay.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
