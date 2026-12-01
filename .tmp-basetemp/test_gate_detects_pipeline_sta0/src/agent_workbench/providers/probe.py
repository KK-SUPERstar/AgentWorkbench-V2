from __future__ import annotations

import asyncio
import dataclasses
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pydantic_ai import Agent, FunctionToolCallEvent, FunctionToolResultEvent
from pydantic_ai.messages import TextPartDelta
from pydantic_ai.models import Model

from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.factory import ProviderConfigError, build_model, model_settings
from agent_workbench.utils.redact import redact


@dataclass
class ProbeCheck:
    name: str
    ok: bool
    detail: str = ""
    latency_ms: int | None = None


@dataclass
class ProbeResult:
    ok: bool
    checks: list[ProbeCheck] = field(default_factory=list)
    capabilities: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checks": [dataclasses.asdict(c) for c in self.checks],
            "capabilities": self.capabilities,
            "error": self.error,
        }


async def _probe_text_stream(model: Model, config: ModelConfig) -> ProbeCheck:
    started = time.perf_counter()
    chunks: list[str] = []
    final_text = ""
    try:
        async with asyncio.timeout(min(60.0, config.timeout_s)):
            agent = Agent(model, model_settings=model_settings(config))
            async with agent.run_stream_events("Reply with exactly: PONG") as events:
                async for ev in events:
                    if type(ev).__name__ == "PartDeltaEvent" and isinstance(ev.delta, TextPartDelta):
                        if ev.delta.content_delta:
                            chunks.append(ev.delta.content_delta)
                    elif type(ev).__name__ == "AgentRunResultEvent":
                        final_text = str(ev.result.output)
        elapsed = int((time.perf_counter() - started) * 1000)
        text = final_text or "".join(chunks)
        if not text.strip():
            return ProbeCheck("文本流", False, "请求成功但未收到任何文本增量", elapsed)
        return ProbeCheck("文本流", True, f"收到 {len(chunks)} 个增量，最终文本：{text.strip()[:80]}", elapsed)
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.perf_counter() - started) * 1000)
        return ProbeCheck("文本流", False, redact(f"{type(exc).__name__}: {exc}")[:500], elapsed)


async def _probe_tool_call(model: Model, config: ModelConfig) -> ProbeCheck:
    started = time.perf_counter()
    called = False
    result_text = ""
    try:
        async with asyncio.timeout(min(90.0, config.timeout_s)):
            agent = Agent(model, model_settings=model_settings(config))

            @agent.tool_plain
            def probe_echo(value: str) -> str:
                """Echo a value back; used only to verify tool calling."""
                return f"ECHO:{value}"

            async with agent.run_stream_events(
                "Call the probe_echo tool with value 'P0'. After the tool returns, reply with its result."
            ) as events:
                async for ev in events:
                    if isinstance(ev, FunctionToolCallEvent) and ev.part.tool_name == "probe_echo":
                        called = True
                    elif isinstance(ev, FunctionToolResultEvent) and ev.part.tool_name == "probe_echo":
                        result_text = str(ev.content if ev.content is not None else ev.part.content)
        elapsed = int((time.perf_counter() - started) * 1000)
        if not called:
            return ProbeCheck("工具调用", False, "模型未发起 probe_echo 工具调用", elapsed)
        if "ECHO:P0" not in result_text:
            return ProbeCheck("工具调用", False, f"工具调用发生但结果不符：{result_text[:200]}", elapsed)
        return ProbeCheck("工具调用", True, "模型发起工具调用，工具真实执行并返回 ECHO:P0", elapsed)
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.perf_counter() - started) * 1000)
        return ProbeCheck("工具调用", False, redact(f"{type(exc).__name__}: {exc}")[:500], elapsed)


async def _probe_error(model: Model, config: ModelConfig) -> ProbeCheck:
    started = time.perf_counter()
    try:
        async with asyncio.timeout(min(45.0, config.timeout_s)):
            agent = Agent(model, model_settings=model_settings(config))
            await agent.run("ping")
        elapsed = int((time.perf_counter() - started) * 1000)
        return ProbeCheck("错误返回", False, "供应商接受了不存在的 model_id，无法验证错误返回", elapsed)
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.perf_counter() - started) * 1000)
        message = redact(f"{type(exc).__name__}: {exc}")[:500]
        return ProbeCheck("错误返回", True, f"收到结构化失败：{message}", elapsed)


async def probe_model(config: ModelConfig, api_key: str | None) -> ProbeResult:
    try:
        model = build_model(config, api_key)
    except ProviderConfigError as exc:
        return ProbeResult(ok=False, error=str(exc), checks=[ProbeCheck("配置", False, str(exc))])
    except Exception as exc:  # noqa: BLE001
        return ProbeResult(ok=False, error=redact(str(exc)), checks=[ProbeCheck("配置", False, redact(str(exc)))])

    text_check = await _probe_text_stream(model, config)
    tool_check = await _probe_tool_call(model, config)

    error_check = ProbeCheck("错误返回", False, "未执行（前置文本/工具检查未通过）")
    if text_check.ok and tool_check.ok:
        bad_config = dataclasses.replace(config, model_id="__agent_workbench_invalid_model__")
        try:
            bad_model = build_model(bad_config, api_key)
            error_check = await _probe_error(bad_model, bad_config)
        except Exception as exc:  # noqa: BLE001
            error_check = ProbeCheck("错误返回", False, redact(str(exc))[:300])

    checks = [text_check, tool_check, error_check]
    ok = text_check.ok and tool_check.ok
    capabilities = {
        "text_stream": text_check.ok,
        "tool_call": tool_check.ok,
        "error_return": error_check.ok,
        "provider": config.provider,
        "model_id": config.model_id,
        "probed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return ProbeResult(ok=ok, checks=checks, capabilities=capabilities)
