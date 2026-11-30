"""记忆 M3 验收截图脚本：真实 AppService + 真实 Qt 控件。

在临时数据目录下构造会话 / 空间 / 自动记录条目 / 人工授权 / 审计记录，
实例化真实 ``MemoryCenterPage`` 逐区截图。不接上游模型，不使用 Mock 数据；
无模态对话框弹出。

输出（``artifacts/acceptance/memory/screenshots/``）：
- 13-memory-center-project.png  项目空间真实条目（含人工授权可读）
- 14-memory-center-grants-audit.png  授权列表 + 访问审计（含 denied 记录）

日志：``screenshot-log-m3.txt``

运行：
    .venv/Scripts/python.exe artifacts/acceptance/memory/screenshot_memory_acceptance.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "screenshots"
LOG = ROOT / "screenshot-log-m3.txt"

LOG_LINES: list[str] = []


def log(message: str) -> None:
    print(message)
    LOG_LINES.append(message)


def _grab(widget: QWidget, name: str) -> None:
    widget.show()
    QApplication.processEvents()
    widget.repaint()
    QApplication.processEvents()
    pix = widget.grab()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    pix.save(str(path))
    log(f"saved {path}")


async def _seed(service) -> dict:
    from agent_workbench.domain.entities import ModelConfig

    model = service.save_model(
        ModelConfig("", "M3 Shot model", "openai", "", "local"), api_key="local-test",
    )
    alpha = service.create_session(name="Alpha 会话", model_config_id=model.id)
    bravo = service.create_session(name="Bravo 会话", model_config_id=model.id)

    project = service.ensure_memory_space("project")
    service.grant_memory_access(alpha.id, project["id"], "write", "persistent")
    await service.upsert_memory_entry(
        project["id"], "项目：回答口径", "先给结论，再列步骤；不确定时说明边界。",
        kind="preference", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )
    service.grant_memory_access(alpha.id, project["id"], "read", "persistent")

    # 真实一轮自动记录：写入会话空间 turn_summary/auto，不产生读授权。
    await service.record_turn_memory(
        session_id=alpha.id, turn_id="turn-m3-shot-1",
        user_text="整理本周待办并归档已完成项", assistant_text="已归档三条，剩余两条待跟进。",
        tool_names=["read"],
    )

    # Bravo 未授权访问一次 → 留下 denied 审计。
    await service.memory_context(session_id=bravo.id)

    return {"alpha": alpha, "bravo": bravo, "project": project}


async def _capture() -> None:
    from agent_workbench.application.service import AppService
    from agent_workbench.ui.design import ThemeManager
    from agent_workbench.ui.memory_center import MemoryCenterPage

    tmp = tempfile.mkdtemp(prefix="awb-m3-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    os.environ["NO_PROXY"] = "127.0.0.1"
    log(f"data dir: {tmp}")

    service = AppService.create()
    try:
        demo = await _seed(service)
        alpha = demo["alpha"]

        ThemeManager.instance().set_mode("light")
        container = QWidget()
        container.resize(1180, 760)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        page = MemoryCenterPage(service)
        layout.addWidget(page)

        # 13 项目空间条目
        page.tabs.setCurrentIndex(1)
        page.project_panel.refresh()
        QApplication.processEvents()
        project_entries = service.list_memory_entries(demo["project"]["id"])
        log(f"[13] 项目条目数={len(project_entries)}")
        _grab(container, "13-memory-center-project.png")

        # 14 授权管理 + 审计
        page.tabs.setCurrentIndex(4)
        page.grants_panel.refresh()
        QApplication.processEvents()
        grants = service.list_memory_grants(session_id=alpha.id)
        log(f"[14] Alpha 有效授权数={len(grants)}")
        _grab(container, "14-memory-center-grants.png")

        page.tabs.setCurrentIndex(5)
        page.audit_panel.refresh()
        QApplication.processEvents()
        logs = service.list_memory_access_log(session_id=demo["bravo"].id)
        denied = [l for l in logs if l["action"] == "denied"]
        log(f"[14] Bravo denied 审计数={len(denied)}")
        _grab(container, "14b-memory-center-audit.png")

        container.close()
    finally:
        await service.shutdown()


def main() -> int:
    QApplication.instance() or QApplication([])
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(_capture())
    except Exception:  # noqa: BLE001
        log(traceback.format_exc())
        raise
    finally:
        LOG.write_text("\n".join(LOG_LINES), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
