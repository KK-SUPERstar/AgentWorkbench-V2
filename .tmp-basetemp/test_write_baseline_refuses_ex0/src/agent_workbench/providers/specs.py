from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderSpec:
    key: str
    label: str
    kind: str  # openai_compatible | openai | anthropic
    default_base_url: str
    default_model: str
    context_limit: int
    max_output: int
    supports_tools: bool = True
    supports_stream: bool = True
    supports_thinking: bool = True
    notes: str = ""


PROVIDERS: dict[str, ProviderSpec] = {
    "deepseek": ProviderSpec(
        key="deepseek",
        label="DeepSeek",
        kind="openai_compatible",
        default_base_url="https://api.deepseek.com",
        default_model="deepseek-v4-pro",
        context_limit=1_048_576,
        max_output=32_768,
        notes="OpenAI-compatible /chat/completions；思考型模型可能返回 reasoning tokens。",
    ),
    "ark": ProviderSpec(
        key="ark",
        label="火山方舟 Ark",
        kind="openai_compatible",
        default_base_url="https://ark.cn-beijing.volces.com/api/v3",
        default_model="",
        context_limit=262_144,
        max_output=32_768,
        notes="model_id 通常填推理接入点 ID（ep-...），不是模型展示名。",
    ),
    "openai": ProviderSpec(
        key="openai",
        label="OpenAI 原生",
        kind="openai",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-5.2",
        context_limit=400_000,
        max_output=32_768,
        notes="使用 OpenAI 原生 /chat/completions；需真实 Key 验证后开放。",
    ),
    "anthropic": ProviderSpec(
        key="anthropic",
        label="Anthropic 原生",
        kind="anthropic",
        default_base_url="https://api.anthropic.com",
        default_model="claude-opus-5-5",
        context_limit=200_000,
        max_output=32_768,
        notes="使用 Anthropic Messages API；需真实 Key 验证后开放。",
    ),
    "custom": ProviderSpec(
        key="custom",
        label="自定义 OpenAI-compatible",
        kind="openai_compatible",
        default_base_url="",
        default_model="",
        context_limit=128_000,
        max_output=8_192,
        notes="填写完整的 base_url（含 /v1 或供应商前缀）。",
    ),
}


def spec_for(key: str) -> ProviderSpec:
    return PROVIDERS.get(key, PROVIDERS["custom"])
