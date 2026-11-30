"""Web Agent 平台化验收：路由、Task 参与、Supervisor 告警。

真实链路：AppService -> Runtime -> SessionWorker -> WebAgentAdapter -> Open WebUI。
不 mock 网页；使用本机已登录的 owui_admin 与未登录的 owui_agent。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare_data_dir(raw: str) -> Path:
    path = Path(raw).expanduser().resolve()
    if path.exists():
        for child in path.rglob("*"):
            if child.is_file():
                child.unlink()
        for child in sorted(path.rglob("*"), reverse=True):
            if child.is_dir():
                child.rmdir()
    path.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(path)
    return path


async def wait_done(service, session_id: str, timeout: float) -> tuple[str, list[str]]:
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        session = service.get_session(session_id)
        status = session.status if session else ""
        if status in ("idle", "failed", "paused"):
            break
        await asyncio.sleep(0.5)
    notes = [m.content for m in service.messages(session_id) if m.role == "system"]
    return status, notes


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--data-dir", default=str(ROOT / ".p0tmp" / "web_platform_data"))
    parser.add_argument("--workspace", default=str(ROOT / ".p0tmp" / "web_platform_ws"))
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    args = parser.parse_args()

    prepare_data_dir(args.data_dir)
    workspace = Path(args.workspace).expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)

    sys.path.insert(0, str(ROOT / "src"))
    from agent_workbench.application.service import AppService  # noqa: E402
    from agent_workbench.adapters.web_profiles import WebAccountStore  # noqa: E402
    from agent_workbench.adapters.registry import route_info  # noqa: E402
    from agent_workbench.domain.entities import ModelConfig  # noqa: E402

    profile_root = Path(os.environ["LOCALAPPDATA"]) / "AgentWorkbench" / "web_profiles"
    accounts = WebAccountStore()
    for account_id, label in (("admin", "admin"), ("guest", "guest")):
        if accounts.get(account_id) is None:
            accounts.create(
                label=label,
                url=args.url,
                user_data_dir=str(profile_root / f"owui_{'admin' if account_id == 'admin' else 'agent'}"),
            )

    report: dict = {
        "data_dir": str(Path(args.data_dir).resolve()),
        "workspace": str(workspace),
        "url": args.url,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "steps": {},
        "ok": False,
    }

    service = AppService.create()
    await service.start()
    try:
        info = route_info("web_playwright") or {}
        report["steps"]["route"] = {
            "available": bool(info.get("available")),
            "label": info.get("label"),
            "adapter": info.get("adapter"),
        }

        admin = service.create_session(
            name="Web 平台验收",
            model_config_id="",
            workspace_path=str(workspace),
            permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
            adapter_type="web_playwright",
            web_account_id="admin",
        )
        report["steps"]["session"] = {
            "id": admin.id,
            "adapter_type": admin.adapter_type,
            "model_config_id": admin.model_config_id,
            "name": admin.name,
        }

        task = service.create_task(
            title="Web Agent 任务参与验收",
            goal="验证 Web 会话可作为 Task 参与者",
            owner_session_id=admin.id,
            session_ids=[admin.id],
            status="draft",
        )
        report["steps"]["task"] = {
            "id": task.id,
            "participants": service.task_sessions(task.id),
            "contains_web_session": admin.id in service.task_sessions(task.id),
        }

        service.send_message(admin.id, "只回复：平台验收。")
        status, notes = await wait_done(service, admin.id, args.timeout)
        turns = [t for t in service.task_turns(task.id)]
        report["steps"]["turn"] = {
            "status": status,
            "notes": notes[-2:],
            "session_turn_count": len(service.repo.turns.list_by_session(admin.id)),
            "task_turns": len(turns),
        }

        service.save_model(
            ModelConfig(
                id="sup-dummy",
                display_name="Supervisor Dummy",
                provider="openai-compatible",
                base_url="http://127.0.0.1:9/v1",
                model_id="dummy",
            )
        )
        guest = service.create_session(
            name="Web 隔离验收",
            model_config_id="",
            workspace_path=str(workspace),
            permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
            adapter_type="web_playwright",
            web_account_id="guest",
        )
        supervisor = service.create_supervisor(
            name="Web 监督验收",
            model_config_id="sup-dummy",
            target_session_ids=[guest.id],
            mode="remind",
        )
        service.send_message(guest.id, "只回复：ok")
        status, notes = await wait_done(service, guest.id, args.timeout)
        alerts = service.supervisor_alerts(supervisor["id"])
        report["steps"]["supervisor"] = {
            "id": supervisor["id"],
            "target": guest.id,
            "session_status": status,
            "note": notes[-1] if notes else "",
            "alerts": [
                {"kind": a.get("kind"), "message": a.get("message"), "status": a.get("status")}
                for a in alerts
            ],
            "ok": any(a.get("kind") in ("turn_failed", "session_failed") for a in alerts),
        }

        report["ok"] = bool(
            report["steps"]["route"]["available"]
            and report["steps"]["task"]["contains_web_session"]
            and report["steps"]["turn"]["status"] == "idle"
            and report["steps"]["supervisor"]["ok"]
        )
    finally:
        await service.shutdown()

    out = ROOT / "artifacts" / "acceptance" / "web_agent_platform.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
