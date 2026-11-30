"""新建会话路由卫生 — 真实控件截图脚本。

输出到 ``screenshots/``：

- 01-api-route-lists-only-api-models.png：
  API 路线下模型框可用，下拉里只有两条真实 API 模型（Ark / DeepSeek），
  Codex 与 Web 两行簿记模型不再冒充可运行模型；
- 02-codex-round-trip-keeps-ark.png：
  选了 Ark 后往返一次 Codex 再回到 API，选中项仍是 Ark，不跳到第 0 项；
- 03-web-profile-drives-route-and-account.png：
  选中 Web 配置后路线卡自动落在 Web、账号框带出真实账号、模型行隐藏；
- 04-codex-route-hides-model-row.png：
  Native（Codex）路线下模型由适配器锁定，模型行隐藏，不会给出可改的假象。

全部使用临时数据目录下的真实 AppService + 真实 ``NewAgentDialog``（离屏渲染），
不接上游模型、不写真实工作台数据库。断言写在截图之前，失败即中止，不产出假证据。

运行：
    .venv/Scripts/python.exe artifacts/acceptance/new-agent-routes/screenshot_routes.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from PySide6.QtWidgets import QApplication, QComboBox, QWidget

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.ui.design import install_theme
from agent_workbench.ui.dialogs_v2 import NewAgentDialog

OUT = os.path.join(os.path.dirname(__file__), "screenshots")


def _build_service() -> AppService:
    tmp = tempfile.mkdtemp(prefix="awb-routes-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    os.environ["NO_PROXY"] = "127.0.0.1"
    return AppService.create()


def _model(service: AppService, name: str, model_id: str) -> ModelConfig:
    return service.save_model(
        ModelConfig("", name, "custom", "http://127.0.0.1:0/v1", model_id),
        api_key="local-test",
    )


def _items(combo: QComboBox) -> list[str]:
    return [str(combo.itemData(i)) for i in range(combo.count())]


def _texts(combo: QComboBox) -> list[str]:
    return [combo.itemText(i) for i in range(combo.count())]


def _grab(widget: QWidget, name: str) -> None:
    widget.show()
    QApplication.processEvents()
    widget.repaint()
    QApplication.processEvents()
    pix = widget.grab()
    path = os.path.join(OUT, name)
    assert pix.save(path), f"failed to save {path}"
    print(f"saved {path}")


async def _capture() -> None:
    service = _build_service()
    try:
        ark = _model(service, "Ark Doubao", "doubao-pro")
        other = _model(service, "DeepSeek Chat", "deepseek-chat")
        service.ensure_codex_model()
        service.ensure_web_model()
        account = service.create_web_account(
            label="本地账号", url="http://127.0.0.1:8080"
        )
        web_profile = service.create_agent(
            name="Web Profile", model_config_id="", adapter_type="web_playwright"
        )

        dialog = NewAgentDialog(service)
        dialog.resize(1080, 730)

        # 01：API 路线的模型下拉只列真实 API 模型。 ------------------------------
        dialog._select_route("pydantic_ai")
        dialog.name.setText("API 会话")
        QApplication.processEvents()
        assert dialog.model.isEnabled(), "API 路线模型框必须可用"
        assert set(_items(dialog.model)) == {ark.id, other.id}, _texts(dialog.model)
        assert dialog.model_row.isVisibleTo(dialog), "API 路线必须露出模型行"
        print("01 models:", _texts(dialog.model), "| selected:", dialog.model.currentText())
        _grab(dialog, "01-api-route-lists-only-api-models.png")

        # 02：Ark → Codex → API 往返后仍停在 Ark。 ---------------------------------
        dialog.model.setCurrentIndex(dialog.model.findData(ark.id))
        QApplication.processEvents()
        assert dialog.model.currentData() == ark.id
        dialog._select_route("codex")
        QApplication.processEvents()
        assert dialog.model.currentData() == service.CODEX_MODEL_ID
        dialog._select_route("pydantic_ai")
        QApplication.processEvents()
        assert dialog.model.currentData() == ark.id, "往返后选中项被劫持"
        print("02 selected:", dialog.model.currentText(), "| items:", _texts(dialog.model))
        _grab(dialog, "02-codex-round-trip-keeps-ark.png")

        # 03：Web 配置驱动路线 + 账号，模型行隐藏。 ---------------------------------
        dialog.agent.setCurrentIndex(dialog.agent.findData(web_profile.id))
        QApplication.processEvents()
        assert dialog.route == "web_playwright"
        assert dialog.web_account.currentData() == account.id
        assert not dialog.model_row.isVisibleTo(dialog), "Web 路线不应露出模型行"
        print("03 route:", dialog.route, "| accounts:", _texts(dialog.web_account))
        _grab(dialog, "03-web-profile-drives-route-and-account.png")

        # 04：Codex 路线模型行隐藏（模型由适配器锁定）。 -----------------------------
        dialog._select_route("codex")
        dialog.name.setText("Native 会话")
        QApplication.processEvents()
        assert not dialog.model_row.isVisibleTo(dialog), "Codex 路线不应露出可编辑模型行"
        print("04 route:", dialog.route, "| model:", dialog.model.currentText())
        _grab(dialog, "04-codex-route-hides-model-row.png")

        dialog.close()

        # 合同层：API 会话不能绑定路线占位行。 ---------------------------------------
        for model_id, label in (
            (service.WEB_MODEL_ID, "Web 占位行"),
            (service.CODEX_MODEL_ID, "Codex 占位行"),
        ):
            try:
                service.create_session(
                    name=f"串线会话/{label}", model_config_id=model_id, adapter_type="pydantic_ai"
                )
            except ValueError as exc:
                print(f"contract rejected {label}: {exc}")
            else:  # pragma: no cover - 触发即说明修复回退
                raise AssertionError(f"{label} 被 API 会话接受了")
    finally:
        await service.shutdown()


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    install_theme(app)
    asyncio.run(_capture())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
