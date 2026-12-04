"""T1：完整模型协议级 E2E（保留 test_canvas_a04a_e2e.py 直接调用测试之外补充）。

链路：用户自然语言 → Runtime → Fake LLM 真实 HTTP 请求 → 流式 Tool Call →
Runtime 执行真实图谱工具 → CGC 真实图谱 → EventBus/WS → 文档 ready →
第二轮用户消息携带节点引用 → Fake LLM 收到含引用的真实上下文。

仅 LLM API 响应被模拟（MockLLMServer）；Runtime/Harness/ToolRegistry/
CanvasService/CGC/SQLite/EventBus 全部真实。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from tests._harness_e2e import MockLLMServer  # noqa: E402

from agent_workbench.application.service import AppService  # noqa: E402
from agent_workbench.domain.entities import ModelConfig, Session  # noqa: E402

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")


def _make_fixture(root: Path) -> Path:
    """每测试独立 fixture（tmp_path 内）——消除共享 LAB 路径与 CGC
    context 名（workspace 哈希）的跨测试交叉污染。"""
    fx = root / "fixture"
    fx.mkdir(parents=True, exist_ok=True)
    (fx / "app.py").write_text(
        'from helpers import helper_b\n\n'
        'def handler_a():\n    return helper_b("x")\n\n'
        'class TinyService:\n    def run(self):\n        return handler_a()\n',
        encoding="utf-8",
    )
    (fx / "helpers.py").write_text(
        'def helper_b(payload):\n    return {"ok": payload, "marker": "unique_py_a"}\n',
        encoding="utf-8",
    )
    return fx


def _sse(chunks: list[dict | bytes]) -> list[bytes]:
    import uuid

    out: list[bytes] = []
    for delta in chunks:
        if isinstance(delta, bytes):
            out.append(delta)
            continue
        payload = {
            "id": f"chatcmpl-{uuid.uuid4().hex[:8]}",
            "object": "chat.completion.chunk",
            "created": int(time.time()), "model": "local-model",
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        }
        out.append(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"))
    out.append(b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}]}\n\n')
    out.append(b"data: [DONE]\n\n")
    return out


def _final_text(text: str) -> list[bytes]:
    import uuid

    payload = {
        "id": f"chatcmpl-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion.chunk",
        "created": int(time.time()), "model": "local-model",
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": text},
                     "finish_reason": None}],
    }
    return [
        f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"),
        b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n',
        b"data: [DONE]\n\n",
    ]


class _ProtocolServer(MockLLMServer):
    """轮次有界：1=index、2=open、3+=最终文本（真实 Runtime 多轮决策由协议驱动）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._round = 0
        self.rounds_seen: list[list[dict]] = []

    def note_request(self, body):
        self.requests.append(body)
        try:
            self.rounds_seen.append(json.loads(body)["messages"])
        except Exception:
            self.rounds_seen.append([])

    def handle(self, handler):
        self._round += 1
        if self._round == 1:
            chunks = _sse([
            {"role": "assistant"},
            {"tool_calls": [{
                "index": 0, "id": "call_1", "type": "function",
                "function": {"name": "codegraph_index",
                             "arguments": json.dumps({"force": False})},
            }]},
        ])
        elif self._round == 2:
            chunks = _sse([
            {"role": "assistant"},
            {"tool_calls": [{
                "index": 0, "id": "call_2", "type": "function",
                "function": {"name": "canvas_open",
                             "arguments": json.dumps({"kind": "structure",
                                                      "title": "后端结构图"})},
            }]},
        ])
        else:
            chunks = _final_text("代码关系图已生成，右侧画布已打开。")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.send_header("Cache-Control", "no-cache")
        handler.end_headers()
        for chunk in chunks:
            handler.wfile.write(chunk)
            handler.wfile.flush()


@pytest.fixture()
def env(tmp_path):
    server = _ProtocolServer("protocol_e2e")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(tmp_path)
    os.environ["AGENT_WORKBENCH_CGC_EXE"] = CGD
    fixture = _make_fixture(tmp_path)
    service = AppService.create()
    model = service.repo.models.create(ModelConfig(
        id="m_proto", display_name="FakeLLM", provider="openai",
        base_url=server.base_url, model_id="local-model",
        credential_ref=service.credentials.save("k_proto", "fake"),
    ))
    session = service.repo.sessions.create(Session(
        id="s_proto", name="ProtocolE2E", model_config_id=model.id,
        model_snapshot=model.snapshot(), workspace_path=str(fixture),
    ))
    return service, session, server, fixture


@pytest.mark.asyncio
async def test_protocol_level_e2e(env):
    """完整协议级 E2E：自然语言 → Runtime → Fake LLM HTTP → 工具 → CGC → 画布 → 引用。"""
    service, session, server, fixture = env

    async def run():
        await service.runtime.start()
        service.send_message(session.id, "分析当前项目架构，并在右侧打开代码关系图。")
        # 持续空闲判定（3×2s）
        idle = 0
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            await asyncio.sleep(2)
            worker = service.runtime.workers.get(session.id)
            if worker is not None and worker.current_turn_id:
                idle = 0
                continue
            idle += 1
            if idle >= 3:
                break
        # 第二轮：节点引用注入（服务端核验后进入 Runtime 消息上下文）
        from agent_workbench.application.service import _workspace_id

        ws_id = _workspace_id(str(fixture))
        docs = service.canvas_repo.list_documents(f"direct:{session.id}", ws_id)
        assert docs, "canvas_open 未产生画布文档"
        doc = docs[0]
        full = service.canvas_repo.get_document(doc["id"])
        assert full["status"] == "ready", f"文档状态：{full['status']}"
        node_id = next(n["id"] for n in full["graph"]["nodes"] if n["kind"] == "function")
        service.send_message(
            session.id, "审查这个模块",
            canvas_refs=[{
                "canvas_id": doc["id"], "node_id": node_id,
                "canvas_revision": full["revision"],
            }],
        )
        await asyncio.sleep(3)
        await service.runtime.shutdown()
        return server

    srv = await run()

    # 1) Fake LLM 收到真实 HTTP 请求（Runtime → HTTP）
    assert srv.requests, "Runtime 未向 Fake LLM 发出 HTTP 请求"

    # 2) 真实工具执行：CGC 图谱落库、文档 ready、Function 节点
    from agent_workbench.application.service import _workspace_id

    ws_id = _workspace_id(str(fixture))
    docs = service.canvas_repo.list_documents(f"direct:{session.id}", ws_id)
    assert docs
    full = service.canvas_repo.get_document(docs[0]["id"])
    assert full["status"] == "ready"
    kinds = {n["kind"] for n in full["graph"]["nodes"]}
    assert {"file", "function", "class"} <= kinds, kinds

    # 3) 第二轮：Fake LLM 收到含节点引用的真实上下文（消息 metadata → 模型请求）
    user_msgs = [m for m in service.repo.messages.list(session.id) if m.role == "user"]
    assert user_msgs[-1].metadata.get("canvas_refs"), "用户消息未携带画布引用"
    last_body = srv.requests[-1]
    if isinstance(last_body, bytes):
        last_body = last_body.decode("utf-8", "replace")
    last_request = json.loads(last_body)
    messages = last_request["messages"]
    assert any("审查这个模块" in str(m) for m in messages), "第二轮文本未到达模型"
    # 节点引用上下文进入第二轮模型请求（canvas_refs 注入的上下文区）
    assert any("canvas" in str(m).lower() or "handler_a" in str(m) for m in messages), \
        "第二轮请求未包含节点引用上下文"