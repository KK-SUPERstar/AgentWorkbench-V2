from __future__ import annotations

from typing import Any

from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.specs import spec_for


class ProviderConfigError(ValueError):
    pass


def build_model(config: ModelConfig, api_key: str | None) -> Model:
    if not api_key:
        raise ProviderConfigError("该模型没有可用 API Key，请先在模型管理中配置")
    spec = spec_for(config.provider)
    base_url = (config.base_url or spec.default_base_url).strip()
    model_id = (config.model_id or spec.default_model).strip()
    if not model_id:
        raise ProviderConfigError("model_id 不能为空")
    if not base_url and spec.kind != "anthropic":
        raise ProviderConfigError("base_url 不能为空")

    if spec.kind == "anthropic":
        # Provider SDKs are heavy (Anthropic alone pulls ~8s of type modules).
        # Import only the selected provider when a model is actually built, so
        # the GUI can show its window before any model session starts.
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        provider = AnthropicProvider(api_key=api_key, base_url=base_url or None)
        return AnthropicModel(model_id, provider=provider)

    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    return OpenAIChatModel(model_id, provider=provider)


def model_settings(config: ModelConfig) -> ModelSettings:
    params: dict[str, Any] = dict(config.params or {})
    settings: dict[str, Any] = {}
    for key in ("temperature", "top_p", "top_k", "max_tokens", "seed", "parallel_tool_calls"):
        if key in params and params[key] is not None:
            settings[key] = params[key]
    if "thinking" in params and params["thinking"]:
        settings["thinking"] = params["thinking"]
    if "extra_body" in params and isinstance(params["extra_body"], dict):
        settings["extra_body"] = params["extra_body"]
    settings.setdefault("max_tokens", config.max_output)
    settings.setdefault("timeout", config.timeout_s)
    return ModelSettings(**settings)
