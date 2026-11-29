from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any

from pydantic_ai import (
    AgentRunResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
)
from pydantic_ai.messages import TextPartDelta

from agent_workbench.adapters.base import AdapterNotAvailable, AgentAdapter
from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.runtime.agent_builder import build_agent
from agent_workbench.tools.context import SessionDeps


class PydanticAIAdapter(AgentAdapter):
    """API Agent adapter. Pydantic AI is an implementation detail behind this class."""

    def __init__(
        self,
        *,
        session: Session,
        model_config: ModelConfig,
        api_key: str,
        deps: SessionDeps,
        conversation: Any,
        inference_semaphore: asyncio.Semaphore | None = None,
    ):
        super().__init__()
        self.session = session
        self.model_config = model_config
        self.api_key = api_key
        self.deps = deps
        self.conversation = conversation
        self.semaphore = inference_semaphore
        self.result: Any | None = None
        self.usage: Any | None = None
        self._task: asyncio.Task | None = None
        self._text: list[str] = []

    async def send_message(self, message: str) -> None:
        if self._task is not None and not self._task.done():
            raise RuntimeError("该适配器已有进行中的请求")
        self._text.clear()
        self._output = ""
        self.result = None
        self.usage = None
        self._status = "running"
        self._task = asyncio.create_task(self._run(message), name=f"adapter-{self.session.id}")

    async def _run(self, message: str) -> None:
        try:
            if self.semaphore is not None:
                async with self.semaphore:
                    await self._run_inner(message)
            else:
                await self._run_inner(message)
        except asyncio.CancelledError:
            self._status = "cancelled"
            self._emit("cancelled", message="用户取消")
            raise
        except Exception as exc:  # noqa: BLE001
            self._status = "failed"
            self._emit("failed", error=f"{type(exc).__name__}: {exc}")
            raise

    async def _run_inner(self, message: str) -> None:
        agent = build_agent(self.session, self.model_config, self.api_key, self.deps)
        self._emit("status", status="running")
        async with agent.run_stream_events(
            message,
            deps=self.deps,
            conversation=self.conversation,
        ) as events:
            async for event in events:
                if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                    delta = event.delta.content_delta or ""
                    if delta:
                        self._text.append(delta)
                        self._emit("text_delta", text=delta)
                elif isinstance(event, FunctionToolCallEvent):
                    part = event.part
                    try:
                        args = part.args_as_dict()
                    except Exception:
                        args = part.args if isinstance(part.args, dict) else {"raw": str(part.args)}
                    self._emit(
                        "tool_call",
                        call_id=part.tool_call_id,
                        tool_name=part.tool_name,
                        args=args,
                    )
                elif isinstance(event, FunctionToolResultEvent):
                    part = event.part
                    content = event.content if event.content is not None else part.content
                    self._emit(
                        "tool_result",
                        call_id=part.tool_call_id,
                        tool_name=part.tool_name,
                        content=content,
                        outcome=getattr(part, "outcome", None),
                    )
                elif isinstance(event, AgentRunResultEvent):
                    self.result = event.result
                    self.usage = event.result.usage
                    self._output = str(event.result.output or "".join(self._text))
        if self.result is None:
            raise RuntimeError("模型运行结束但没有返回最终结果")
        self._status = "completed"
        self._emit("completed", output=self._output, usage=self.usage_dict())

    async def wait_for_completion(self) -> None:
        if self._task is None:
            return
        await self._task

    async def get_output(self) -> str:
        return self._output

    async def get_status(self) -> str:
        return self._status

    async def cancel(self) -> None:
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        if self._status not in ("completed", "failed"):
            self._status = "cancelled"

    def usage_dict(self) -> dict[str, Any]:
        usage = self.usage
        if usage is None:
            return {}
        return {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "requests": usage.requests,
            "tool_calls": usage.tool_calls,
            "cost": str(usage.cost) if usage.cost is not None else None,
            "details": usage.details,
        }


class WebPlaywrightAdapter(AgentAdapter):
    """Placeholder for the V1.1 web adapter; deliberately refuses to run.

    A Web Agent must not be presented as available until its own P0 proves
    DOM selectors, completion detection and platform terms compliance.
    """

    async def send_message(self, message: str) -> None:
        raise AdapterNotAvailable("Web Agent 未通过独立 P0，V1.0 不启用")

    async def wait_for_completion(self) -> None:
        raise AdapterNotAvailable("Web Agent 未通过独立 P0，V1.0 不启用")

    async def get_output(self) -> str:
        return ""

    async def get_status(self) -> str:
        return "unavailable"

    async def cancel(self) -> None:
        return None
