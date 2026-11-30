from __future__ import annotations

import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel

from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.factory import (
    ProviderConfigError,
    build_http_client,
    build_model,
    model_settings,
)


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


def test_build_http_client_default_timeouts():
    cfg = ModelConfig(
        id="m", display_name="x", provider="deepseek", base_url="x", model_id="y",
        timeout_s=180.0,
    )
    client = build_http_client(cfg)
    timeout = client.timeout
    assert timeout.connect == 10.0
    assert timeout.read == 180.0
    assert timeout.write == 30.0
    assert timeout.pool == 10.0


def test_build_http_client_params_override():
    cfg = ModelConfig(
        id="m", display_name="x", provider="deepseek", base_url="x", model_id="y",
        timeout_s=180.0,
        params={
            "connect_timeout_s": 3.0,
            "read_timeout_s": 45.0,
            "write_timeout_s": 12.0,
            "pool_timeout_s": 7.0,
        },
    )
    client = build_http_client(cfg)
    timeout = client.timeout
    assert timeout.connect == 3.0
    assert timeout.read == 45.0
    assert timeout.write == 12.0
    assert timeout.pool == 7.0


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
