"""Web Agent 真实端到端：GUI 同款链路（AppService -> Runtime -> SessionWorker -> WebAgentAdapter）。

验证四件事：
1. 绑定 Web 账号后，会话能驱动真实网页（Open WebUI）完成一轮对话。
2. 网页模型通过本地 MCP 工具读工作区文件（工具表里有真实 read_file）。
3. 关掉 Runtime 再启动，同一会话能回到原对话 URL 继续聊（上下文恢复）。
4. 另一个未登录账号被真实隔离：同一平台、不同 profile，会话明确失败在登录检查。

    python scripts/web_agent_e2e.py --timeout 180
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare_data_dir(value: str) -> Path:
    target = Path(value).expanduser().resolve()
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(target)
    return target


async def wait_for_reply(service, session_id: str, timeout: float, since: int = 0) -> tuple[list, list, str]:
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        session = service.get_session(session_id)
        status = session.status if session else ""
        messages = service.messages(session_id)
        assistant_count = len([m for m in messages if m.role == "assistant"])
        if assistant_count > since:
            break
        if status in ("failed", "paused"):
            break
        await asyncio.sleep(0.5)
    messages = service.messages(session_id)
    assistant = [m for m in messages if m.role == "assistant"]
    notes = [m for m in messages if m.role == "system"]
    return assistant, notes, status


async def run(args) -> dict:
    data_dir = prepare_data_dir(args.data_dir)
    workspace = Path(args.workspace).expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "README.md").write_text("# 计算器项目\n\n运行 pytest 验证。\n", encoding="utf-8")

    sys.path.insert(0, str(ROOT / "src"))
    from agent_workbench.application.service import AppService  # noqa: E402
    from agent_workbench.adapters.web_profiles import WebAccountStore, WebSessionStore  # noqa: E402

    profile_root = Path(os.environ["LOCALAPPDATA"]) / "AgentWorkbench" / "web_profiles"
    accounts = WebAccountStore()
    if accounts.get("owui_admin") is None:
        accounts.create(
            label="owui_admin",
            url=args.url,
            user_data_dir=str(profile_root / "owui_admin"),
        )
    if accounts.get("owui_agent") is None:
        accounts.create(
            label="owui_agent",
            url=args.url,
            user_data_dir=str(profile_root / "owui_agent"),
        )

    report: dict = {
        "data_dir": str(data_dir),
        "workspace": str(workspace),
        "url": args.url,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "phases": {},
        "ok": False,
    }

    service = AppService.create()
    await service.start()
    session_id = ""
    try:
        session = service.create_session(
            name="",
            model_config_id="",
            workspace_path=str(workspace),
            permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
            adapter_type="web_playwright",
            web_account_id="owui_admin",
        )
        session_id = session.id
        report["session_id"] = session_id
        report["session_name"] = session.name
        report["model_config_id"] = session.model_config_id

        baseline = len([m for m in service.messages(session_id) if m.role == "assistant"])
        t0 = time.perf_counter()
        service.send_message(session_id, "请记住数字 731，稍后我会让你复述。现在只回复：已记住。")
        assistant, notes, status = await wait_for_reply(service, session_id, args.timeout, baseline)
        report["phases"]["remember"] = {
            "status": status,
            "reply": assistant[-1].content if assistant else "",
            "notes": [m.content for m in notes][-3:],
            "elapsed_s": round(time.perf_counter() - t0, 1),
        }

        baseline = len([m for m in service.messages(session_id) if m.role == "assistant"])
        t0 = time.perf_counter()
        service.send_message(
            session_id,
            "读取工作区里的 README.md，告诉我第一行的一级标题是什么。必须使用工具，"
            "最后用 FINAL: 开头给出标题。",
        )
        assistant, notes, status = await wait_for_reply(service, session_id, args.timeout, baseline)
        tools = service.tool_calls(session_id)
        report["phases"]["tool"] = {
            "status": status,
            "reply": assistant[-1].content if assistant else "",
            "tool_calls": [
                {"tool": t.tool_name, "status": t.status, "exit_code": t.exit_code}
                for t in tools
            ],
            "elapsed_s": round(time.perf_counter() - t0, 1),
        }
        report["conversation_url"] = WebSessionStore().get(session_id).get("conversation_url", "")
    finally:
        await service.shutdown()

    # ---- restart: same data dir, same session id ----
    service = AppService.create()
    await service.start()
    try:
        baseline = len([m for m in service.messages(session_id) if m.role == "assistant"])
        t0 = time.perf_counter()
        service.send_message(
            session_id,
            "不要调用任何工具，也不要重新读文件。直接回答：我让你记住的数字是多少？用 FINAL: 开头。",
        )
        assistant, notes, status = await wait_for_reply(service, session_id, args.timeout, baseline)
        report["phases"]["restore"] = {
            "status": status,
            "reply": assistant[-1].content if assistant else "",
            "notes": [m.content for m in notes][-3:],
            "elapsed_s": round(time.perf_counter() - t0, 1),
        }

        # ---- isolated second account (not logged in on purpose) ----
        isolated = service.create_session(
            name="Web 隔离账号",
            model_config_id="",
            workspace_path=str(workspace),
            permissions={"read": True},
            adapter_type="web_playwright",
            web_account_id="owui_agent",
        )
        t0 = time.perf_counter()
        service.send_message(isolated.id, "只回复：你好。")
        assistant, notes, status = await wait_for_reply(service, isolated.id, min(args.timeout, 90))
        report["phases"]["isolated"] = {
            "session_id": isolated.id,
            "status": status,
            "reply": assistant[-1].content if assistant else "",
            "notes": [m.content for m in notes][-3:],
            "elapsed_s": round(time.perf_counter() - t0, 1),
        }
    finally:
        await service.shutdown()

    remember = report["phases"].get("remember", {})
    tool = report["phases"].get("tool", {})
    restore = report["phases"].get("restore", {})
    isolated = report["phases"].get("isolated", {})
    report["ok"] = bool(
        "已记住" in (remember.get("reply") or "")
        and any(t["tool"] == "read_file" and t["status"] == "success" for t in tool.get("tool_calls", []))
        and "计算器项目" in (tool.get("reply") or "")
        and "731" in (restore.get("reply") or "")
        and isolated.get("status") == "failed"
        and any("登录" in note for note in isolated.get("notes", []))
    )
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(ROOT / ".p0tmp" / "web_e2e_data"))
    parser.add_argument("--workspace", default=str(ROOT / ".p0tmp" / "web_ws"))
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "acceptance" / "web_agent_e2e.json"))
    args = parser.parse_args()
    report = asyncio.run(run(args))
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    summary = {k: report.get(k) for k in ("ok", "session_id", "conversation_url", "phases")}
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str)[:5000])
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
