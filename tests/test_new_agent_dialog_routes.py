"""Regression tests for NewAgentDialog route/model selection.

Three reported defects:

1. The model box was effectively unusable on the API route: the Codex and Web
   bookkeeping rows were listed as API models (and being newest they were the
   default), which also let an "API" session bind a Codex/Web model row.
2. An Ark pick on the API route followed a Codex round-trip into the Codex
   pseudo-model. The earlier test only had a single API model, so the "index 0"
   fallback made it pass without ever exercising the bug.
3. A Web Agent profile could not create a session: the dialog dropped the
   selected account because it only forwarded it for profile-less sessions.

Every test drives the real widgets + real AppService against an isolated data
dir (tmp_path), so nothing touches the live workbench database.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from agent_workbench.adapters.web_profiles import WebSessionStore
from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.ui.dialogs_v2 import NewAgentDialog


def _service(tmp_path, monkeypatch) -> AppService:
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    QApplication.instance() or QApplication([])
    return AppService.create()


def _model(service: AppService, name: str, model_id: str) -> ModelConfig:
    return service.save_model(
        ModelConfig("", name, "custom", "http://127.0.0.1:0/v1", model_id),
        api_key="local-test",
    )


def _stock_models(service: AppService) -> tuple[ModelConfig, ModelConfig]:
    """Two API models plus both route placeholders, i.e. the reported state."""
    ark = _model(service, "Ark Doubao", "doubao-pro")
    other = _model(service, "DeepSeek Chat", "deepseek-chat")
    service.ensure_codex_model()
    service.ensure_web_model()
    return ark, other


def _open(service: AppService) -> NewAgentDialog:
    dialog = NewAgentDialog(service)
    dialog.show()
    app = QApplication.instance()
    assert app is not None
    app.processEvents()
    return dialog


def _items(combo) -> list[str]:
    return [str(combo.itemData(i)) for i in range(combo.count())]


@pytest.mark.asyncio
async def test_api_route_offers_only_api_models(tmp_path, monkeypatch):
    """Defect 1: no Codex/Web bookkeeping row may masquerade as an API model."""
    service = _service(tmp_path, monkeypatch)
    try:
        ark, other = _stock_models(service)
        dialog = _open(service)
        dialog.cards["pydantic_ai"].clicked.emit("pydantic_ai")
        QApplication.instance().processEvents()

        assert dialog.route == "pydantic_ai"
        assert dialog.model.isEnabled(), "model box disabled on the API route"
        assert set(_items(dialog.model)) == {ark.id, other.id}
        assert dialog.model.currentData() in (ark.id, other.id)
        # The settings page still sees every row; only the runnable list is
        # narrowed. The placeholder rows must survive for Codex/Web sessions.
        assert len(service.list_models(enabled_only=True)) == 4
        assert len(service.list_api_models()) == 2
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_ark_pick_survives_codex_round_trip(tmp_path, monkeypatch):
    """Defect 2: a Codex round-trip must not hijack the API selection."""
    service = _service(tmp_path, monkeypatch)
    try:
        ark, other = _stock_models(service)
        dialog = _open(service)
        dialog.cards["pydantic_ai"].clicked.emit("pydantic_ai")
        QApplication.instance().processEvents()

        dialog.model.setCurrentIndex(dialog.model.findData(ark.id))
        QApplication.instance().processEvents()
        assert dialog.model.currentData() == ark.id

        dialog.cards["codex"].clicked.emit("codex")
        QApplication.instance().processEvents()
        assert dialog.model.currentData() == service.CODEX_MODEL_ID

        dialog.cards["pydantic_ai"].clicked.emit("pydantic_ai")
        QApplication.instance().processEvents()
        assert dialog.model.currentData() == ark.id, "selection jumped away from Ark"
        # A second round-trip must stay stable instead of drifting to item 0.
        dialog.cards["codex"].clicked.emit("codex")
        QApplication.instance().processEvents()
        dialog.cards["pydantic_ai"].clicked.emit("pydantic_ai")
        QApplication.instance().processEvents()
        assert dialog.model.currentData() == ark.id
        assert dialog.model.currentData() not in (service.WEB_MODEL_ID, service.CODEX_MODEL_ID)
        assert other.id in _items(dialog.model)
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_profile_and_route_cards_do_not_cross_wire(tmp_path, monkeypatch):
    """Defect 3: profile owns the route; a card click releases the profile."""
    service = _service(tmp_path, monkeypatch)
    try:
        ark, _other = _stock_models(service)
        codex_agent = service.create_agent(
            name="Codex Profile", model_config_id=ark.id, adapter_type="codex"
        )
        api_agent = service.create_agent(
            name="API Profile", model_config_id=ark.id, adapter_type="pydantic_ai"
        )
        dialog = _open(service)

        dialog.agent.setCurrentIndex(dialog.agent.findData(codex_agent.id))
        QApplication.instance().processEvents()
        assert dialog.route == "codex", "profile did not drive the route card"
        assert dialog.model.currentData() == service.CODEX_MODEL_ID

        dialog.cards["pydantic_ai"].clicked.emit("pydantic_ai")
        QApplication.instance().processEvents()
        assert dialog.route == "pydantic_ai"
        assert dialog.agent.currentData() is None, "card click kept a stale profile"

        dialog.agent.setCurrentIndex(dialog.agent.findData(api_agent.id))
        QApplication.instance().processEvents()
        assert dialog.route == "pydantic_ai"
        assert dialog.model.currentData() == ark.id
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_codex_profile_is_bound_to_its_own_model_row(tmp_path, monkeypatch):
    """A codex profile must not advertise an API model it will never run."""
    service = _service(tmp_path, monkeypatch)
    try:
        ark, _other = _stock_models(service)
        profile = service.create_agent(name="Codex", model_config_id=ark.id, adapter_type="codex")
        assert profile.model_config_id == service.CODEX_MODEL_ID
        updated = service.update_agent(profile)
        assert updated.model_config_id == service.CODEX_MODEL_ID
        with pytest.raises(ValueError, match="占位"):
            service.create_agent(
                name="Bad API profile",
                model_config_id=service.CODEX_MODEL_ID,
                adapter_type="pydantic_ai",
            )
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_api_session_rejects_route_placeholder_model(tmp_path, monkeypatch):
    """The contract, not just the combo box, refuses the cross-wired model."""
    service = _service(tmp_path, monkeypatch)
    try:
        _stock_models(service)
        with pytest.raises(ValueError, match="占位"):
            service.create_session(
                name="串线会话",
                model_config_id=service.WEB_MODEL_ID,
                adapter_type="pydantic_ai",
            )
        with pytest.raises(ValueError, match="占位"):
            service.create_session(
                name="串线会话 2",
                model_config_id=service.CODEX_MODEL_ID,
                adapter_type="pydantic_ai",
            )
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_web_profile_session_keeps_account_and_route(tmp_path, monkeypatch):
    """Defect 3 (end to end): a Web profile still binds a browser account."""
    service = _service(tmp_path, monkeypatch)
    try:
        _stock_models(service)
        account = service.create_web_account(label="本地账号", url="http://127.0.0.1:8080")
        profile = service.create_agent(
            name="Web Profile", model_config_id="", adapter_type="web_playwright"
        )
        dialog = _open(service)
        dialog.agent.setCurrentIndex(dialog.agent.findData(profile.id))
        QApplication.instance().processEvents()
        # _validate() is the create-button gate, and a session must have a name
        # before the gate opens; name it first so the assertion tests the route
        # and account wiring instead of the empty name box.
        dialog.name.setText("Web 会话")

        assert dialog.route == "web_playwright"
        assert dialog.web_account.currentData() == account.id
        assert dialog._validate(False) is True, dialog.error.text()

        dialog._save()
        QApplication.instance().processEvents()
        session = dialog.created
        assert session is not None, dialog.error.text()
        assert session.adapter_type == "web_playwright"
        assert session.model_config_id == service.WEB_MODEL_ID
        assert session.agent_id == profile.id
        # WebSessionStore.get() returns the per-session record (account_id plus
        # an optional conversation_url), not the bare account id.
        assert WebSessionStore().get(session.id)["account_id"] == account.id
    finally:
        await service.shutdown()
