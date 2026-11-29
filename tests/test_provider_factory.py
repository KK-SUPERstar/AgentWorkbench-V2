from __future__ import annotations

import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel

from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.factory import ProviderConfigError, build_model, model_settings


def test_openai_compatible_factory():
    cfg = ModelConfig(
        id="m1", display_name="DeepSeek", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro", max_output=4096,
    )
    model = build_model(cfg, "sk-test")
    assert isinstance(model, OpenAIChatModel)


def test_anthropic_factory():
    cfg = ModelConfig(
        id="m2", display_name="Claude", provider="anthropic",
        base_url="https://api.anthropic.com", model_id="claude-opus-5-5",
    )
    model = build_model(cfg, "sk-ant-test")
    assert isinstance(model, AnthropicModel)


def test_missing_key_rejected():
    cfg = ModelConfig(id="m", display_name="x", provider="deepseek", base_url="x", model_id="y")
    with pytest.raises(ProviderConfigError):
        build_model(cfg, None)


def test_model_settings_mapping():
    cfg = ModelConfig(
        id="m", display_name="x", provider="deepseek", base_url="x", model_id="y",
        max_output=1234, timeout_s=77, params={"temperature": 0.2, "top_p": 0.9},
    )
    settings = model_settings(cfg)
    assert settings["max_tokens"] == 1234
    assert settings["timeout"] == 77
    assert settings["temperature"] == 0.2
    assert settings["top_p"] == 0.9
