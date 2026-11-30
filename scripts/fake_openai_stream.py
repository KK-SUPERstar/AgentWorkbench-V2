"""Minimal OpenAI-compatible streaming server for acceptance tests.

It lets the real Pydantic AI adapter, the real runtime and the real WebSocket
stream be exercised without an external provider or API cost.

Behaviour:
- POST /v1/chat/completions with ``stream=true`` returns SSE chunks.
- If the last user message contains ``TOOL`` and no tool result is present yet,
  the first response is a tool call to ``list_files`` (so the runtime executes a
  real local tool), then the follow-up response streams a final answer.
- If the last user message mentions ``probe_echo``, the first response is a tool
  call to ``probe_echo`` with value ``P0`` so the model-probe tool check passes.
- Requests for ``__agent_workbench_invalid_model__`` return 404 so the probe
  error-return check sees a structured failure.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()
STARTED = time.time()


def _chunk(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _base(model: str) -> dict:
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion.chunk",
        "created": int(STARTED),
        "model": model,
    }


@app.get("/v1/models")
async def models() -> dict:
    return {"object": "list", "data": [{"id": "fake-stream", "object": "model", "owned_by": "acceptance"}]}


@app.post("/v1/chat/completions")
async def completions(request: Request):
    body = await request.json()
    model = str(body.get("model") or "fake-stream")
    if "__agent_workbench_invalid_model__" in model:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "message": "model not found",
                    "type": "invalid_request_error",
                    "code": "model_not_found",
                }
            },
        )
    messages = body.get("messages") or []
    stream = bool(body.get("stream"))
    last_user = ""
    has_tool_result = False
    for message in messages:
        role = message.get("role")
        if role == "user":
            last_user = str(message.get("content") or "")
        if role == "tool":
            has_tool_result = True

    wants_probe = "probe_echo" in last_user and not has_tool_result
    wants_tool = ("TOOL" in last_user or wants_probe) and not has_tool_result
    tool_name = "probe_echo" if wants_probe else "list_files"
    tool_args = {"value": "P0"} if wants_probe else {"path": "."}

    if not stream:
        if wants_tool:
            return JSONResponse({
                "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
                "object": "chat.completion",
                "created": int(STARTED),
                "model": model,
                "choices": [{
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_fake_1",
                            "type": "function",
                            "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
                        }],
                    },
                }],
            })
        return JSONResponse({
            "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": int(STARTED),
            "model": model,
            "choices": [{
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "非流式应答"},
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        })

    async def event_stream():
        first = _base(model)
        first["choices"] = [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]
        yield _chunk(first)
        await asyncio.sleep(0.05)

        if wants_tool:
            call = _base(model)
            call["choices"] = [{
                "index": 0,
                "delta": {
                    "tool_calls": [{
                        "index": 0,
                        "id": "call_fake_1",
                        "type": "function",
                        "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
                    }]
                },
                "finish_reason": None,
            }]
            yield _chunk(call)
            finish = _base(model)
            finish["choices"] = [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]
            yield _chunk(finish)
            yield "data: [DONE]\n\n"
            return

        pieces = ["流式", "应答", "：", "第一段", "，", "第二段", "，", "完成。"]
        if has_tool_result:
            pieces = ["工具", "已执行", "，", "这是", "最终答案", "。"]
        for piece in pieces:
            chunk = _base(model)
            chunk["choices"] = [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]
            yield _chunk(chunk)
            await asyncio.sleep(0.08)
        end = _base(model)
        end["choices"] = [{"index": 0, "delta": {}, "finish_reason": "stop"}]
        end["usage"] = {"prompt_tokens": 12, "completion_tokens": len(pieces) * 2, "total_tokens": 12 + len(pieces) * 2}
        yield _chunk(end)
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def main() -> int:
    import uvicorn

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8811
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())