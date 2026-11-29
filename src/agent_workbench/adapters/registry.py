from __future__ import annotations

from agent_workbench.adapters.base import AdapterNotAvailable, AgentAdapter
from agent_workbench.adapters.pydantic_ai import PydanticAIAdapter
from agent_workbench.adapters.web_playwright import WebPlaywrightAdapter


def create_adapter(adapter_type: str, **kwargs) -> AgentAdapter:
    if adapter_type in ("pydantic_ai", "api", ""):
        return PydanticAIAdapter(**kwargs)
    if adapter_type == "web_playwright":
        return WebPlaywrightAdapter()
    raise AdapterNotAvailable(f"未知 Agent 适配器：{adapter_type}")
