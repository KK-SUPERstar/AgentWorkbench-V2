"""P1 UI acceptance: Task table relates Task, Agent, Turn and Delivery."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acceptance" / "p1_ui.json"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["AGENT_WORKBENCH_DATA_DIR"] = tempfile.mkdtemp(prefix="aw_p1_ui_")

from PySide6.QtWidgets import QApplication  # noqa: E402
import qasync  # noqa: E402


async def main() -> int:
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig
    from agent_workbench.ui.bridge import UiBridge
    from agent_workbench.ui.main_window import MainWindow
    from agent_workbench.ui.task_dialogs import TaskManagerDialog

    app = QApplication.instance() or QApplication(sys.argv)
    service = AppService.create()
    model = service.save_model(ModelConfig(
        id="", display_name="UI-only model", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
        context_limit=128_000, max_output=256, timeout_s=30,
    ), api_key="ui-smoke-not-a-real-key")
    owner = service.create_session(name="UI-Owner", model_config_id=model.id)
    agent = service.create_session(name="UI-Agent", model_config_id=model.id)
    task = service.create_task(
        title="UI关联任务", goal="验证 Task/Agent/Turn/Delivery 展示",
        status="running", owner_session_id=owner.id, session_ids=[owner.id, agent.id],
        budget={"max_model_calls": 1},
    )
    service.repo.tasks.set_status(task.id, "paused", progress={
        "budget_blocked": {"blocked": True},
        "budget_block_reason": "任务预算已达上限：模型调用 1/1",
        "recovery_required": True,
        "recovery_reason": "budget_exceeded",
    })
    collab = Collaboration(
        id="collab_ui", mode="active", initiator_session_id=owner.id,
        partner_session_id=agent.id, direction="two_way", status="running",
        max_deliveries=5, initial_task="ui", task_id=task.id,
    )
    service.repo.collaborations.create(collab)
    service.repo.collaborations.add_member(collab.id, owner.id, "initiator")
    service.repo.collaborations.add_member(collab.id, agent.id, "partner")
    delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id="dlv_ui", collaboration_id=collab.id,
        sender_session_id=owner.id, recipient_session_id=agent.id,
        source_turn_id=None, causation_id=None, body="ui", task_id=task.id,
    )
    assert delivery is not None and reason == "ok", reason
    service.repo.collaborations.update_status(collab.id, "paused")
    service.repo.deliveries.mark_uncertain("dlv_ui", "UI 验收：不确定投递")
    turn = service.repo.turns.create(
        turn_id="turn_ui", session_id=agent.id, trigger="delivery",
        collaboration_id=collab.id, source_delivery_id="dlv_ui",
        task_id=task.id, status="interrupted",
    )

    dialog = TaskManagerDialog(service)
    headers = [dialog.table.horizontalHeaderItem(i).text() for i in range(dialog.table.columnCount())]
    row_values = [dialog.table.item(0, i).text() for i in range(dialog.table.columnCount())]
    detail = dialog.detail.toPlainText()
    checks = {
        "column_count_8": dialog.table.columnCount() == 8,
        "headers": headers,
        "row_values": row_values,
        "row_status_paused": row_values[1] == "paused",
        "agent_count": row_values[2] == "2",
        "turn_count": row_values[3] == "1",
        "delivery_count": row_values[4] == "1",
        "recovery_marked": row_values[6] == "需恢复",
        "detail_task": task.id in detail,
        "detail_agent": agent.id in detail,
        "detail_turn": turn.id in detail,
        "detail_delivery": "dlv_ui" in detail,
        "detail_budget": "任务预算已达上限" in detail,
        "dialog_constructed": True,
    }

    window = MainWindow(service, UiBridge(service.event_bus))
    window._update_recovery_notice()
    checks["main_recovery_text"] = window.recovery_label.text()
    checks["main_recovery_visible"] = "需人工恢复任务" in window.recovery_label.text()
    window.close()
    dialog.close()

    ok = all(
        value for key, value in checks.items()
        if key not in ("headers", "row_values", "main_recovery_text")
    )
    result = {"ok": bool(ok), "task_id": task.id, "session_ids": [owner.id, agent.id],
              "turn_id": turn.id, "delivery_id": "dlv_ui", "checks": checks}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    app = QApplication.instance() or QApplication(sys.argv)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        code = loop.run_until_complete(main())
    raise SystemExit(code)
