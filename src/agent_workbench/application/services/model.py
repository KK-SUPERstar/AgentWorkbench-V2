"""Model domain: model configs (R2.2 batch 1)."""

from __future__ import annotations

from typing import Any

from agent_workbench.application.service_base import ServiceBase
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.probe import ProbeResult
from agent_workbench.utils.ids import new_id

ROUTE_PLACEHOLDER_PROVIDERS = frozenset({"codex", "web"})
CODEX_MODEL_ID = "codex-app-server"
WEB_MODEL_ID = "web-browser"


class ModelService(ServiceBase):
    """Owns model configuration rows and their credentials."""

    domain = "model"
    ROUTE_PLACEHOLDER_PROVIDERS = ROUTE_PLACEHOLDER_PROVIDERS
    CODEX_MODEL_ID = CODEX_MODEL_ID
    WEB_MODEL_ID = WEB_MODEL_ID

    def __init__(self, *, repo: Any, credentials: Any | None = None,
                 runtime: Any | None = None, event_bus: Any | None = None) -> None:
        super().__init__(repo=repo, runtime=runtime, event_bus=event_bus)
        self.credentials = credentials

    def list_models(self, *, enabled_only: bool = False) -> list[ModelConfig]:
        return self.repo.models.list(enabled_only=enabled_only)

    def is_route_placeholder(self, model: ModelConfig | None) -> bool:
        if model is None:
            return False
        if model.provider in self.ROUTE_PLACEHOLDER_PROVIDERS:
            return True
        if str(model.id) in (self.CODEX_MODEL_ID, self.WEB_MODEL_ID):
            return True
        return str((model.capabilities or {}).get("route") or "") in {"native", "web"}

    def list_api_models(self, *, enabled_only: bool = True) -> list[ModelConfig]:
        return [m for m in self.list_models(enabled_only=enabled_only)
                if not self.is_route_placeholder(m)]

    def get_model(self, model_id: str) -> ModelConfig | None:
        return self.repo.models.get(model_id)

    def save_model(self, config: ModelConfig, api_key: str | None = None) -> ModelConfig:
        if config.id is None or not config.id:
            config.id = new_id("model")
        if api_key:
            secret_id = config.credential_ref or new_id("cred")
            self.credentials.save(secret_id, api_key)
            config.credential_ref = secret_id
        existing = self.repo.models.get(config.id)
        if existing is None:
            return self.repo.models.create(config)
        return self.repo.models.update(config)

    def delete_model(self, model_id: str) -> None:
        config = self.repo.models.get(model_id)
        if config is None:
            return
        self.repo.models.delete(model_id)
        self.credentials.delete(config.credential_ref)

    async def probe_model(self, config: ModelConfig, api_key: str | None = None) -> ProbeResult:
        from agent_workbench.providers.probe import probe_model

        key = api_key or self.credentials.load(config.credential_ref)
        result = await probe_model(config, key)
        if result.ok:
            merged = dict(config.capabilities or {})
            merged.update(result.capabilities)
            config.capabilities = merged
            if self.repo.models.get(config.id):
                self.repo.models.update(config)
        return result

    def ensure_codex_model(self) -> ModelConfig:
        existing = self.repo.models.get(self.CODEX_MODEL_ID)
        if existing is not None:
            return existing
        config = ModelConfig(
            id=self.CODEX_MODEL_ID,
            display_name="Codex（ChatGPT 账号）",
            provider="codex",
            base_url="",
            model_id="codex",
            credential_ref=None,
            context_limit=0,
            max_output=0,
            timeout_s=3600.0,
            capabilities={"route": "native", "owned_by": "codex-app-server"},
        )
        self.repo.models.create(config)
        return config

    def ensure_web_model(self) -> ModelConfig:
        existing = self.repo.models.get(self.WEB_MODEL_ID)
        if existing is not None:
            return existing
        config = ModelConfig(
            id=self.WEB_MODEL_ID,
            display_name="Web（浏览器账号）",
            provider="web",
            base_url="",
            model_id="web-session",
            credential_ref=None,
            context_limit=0,
            max_output=0,
            timeout_s=600.0,
            capabilities={"route": "web", "owned_by": "browser-profile"},
        )
        self.repo.models.create(config)
        return config
