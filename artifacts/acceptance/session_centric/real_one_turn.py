from __future__ import annotations

import asyncio
import os

os.environ["AGENT_WORKBENCH_DATA_DIR"] = r"C:\Users\admin\AppData\Local\Temp\aw_acceptance"

from agent_workbench.application.service import AppService  # noqa: E402


async def main() -> None:
    service = AppService.create()
    await service.start()
    try:
        session_id = "sess_desktop_a"
        service.send_message(session_id, "只回复两个字：收到。不要调用任何工具。")
        last = None
        for _ in range(180):
            await asyncio.sleep(1)
            turns = service.repo.turns.list_by_session(session_id, limit=5)
            if turns:
                last = turns[-1]
                if last.status not in ("queued", "running"):
                    break
        print("TURN", last.id if last else None, last.status if last else None, last.error if last else None)
        messages = service.messages(session_id)
        for message in messages[-3:]:
            print("MSG", message.role, message.kind, (message.content or "")[:120])
        print("CONNECTION", service.get_session(session_id).connection_state)
    finally:
        await service.shutdown()


asyncio.run(main())
