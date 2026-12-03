"""R3 / A09：WebSocket 丢帧后的显式补快照信号。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A09：

- 旧实现队列满时静默丢弃最老事件，连接仍然"正常"，前端只检测序号倒退，
  因此陈旧快照不会触发补拉。
- 新实现丢帧时向该客户端发送 ``resync_required``。

注意：全局事件 seq 在过滤订阅下本来就可能跳号，因此这里只断言"丢帧会通知"，
不把任何跳号都当成丢包。
"""

from __future__ import annotations

import asyncio

from agent_workbench.api.events import EventHub, _Client
from agent_workbench.api.logging_setup import LogHub
from agent_workbench.runtime.events import EventBus


def _hub(tmp_path) -> EventHub:
    return EventHub(EventBus(), asyncio.get_running_loop(), LogHub(tmp_path))


def test_queue_overflow_sends_resync_required(tmp_path):
    async def scenario():
        hub = _hub(tmp_path)
        client = _Client(None, None)
        # 只留一个槽位，制造溢出。
        client.queue = asyncio.Queue(maxsize=1)
        hub._clients.add(client)

        hub._fanout({"kind": "assistant_delta", "session_id": "s1", "seq": 1})
        hub._fanout({"kind": "assistant_delta", "session_id": "s1", "seq": 2})

        messages = []
        while not client.queue.empty():
            messages.append(client.queue.get_nowait())
        assert any(m.get("type") == "resync_required" for m in messages), messages
        assert hub.dropped >= 1

    asyncio.run(scenario())


def test_no_drop_no_resync(tmp_path):
    async def scenario():
        hub = _hub(tmp_path)
        client = _Client(None, None)
        hub._clients.add(client)
        hub._fanout({"kind": "assistant_delta", "session_id": "s1", "seq": 1})
        messages = []
        while not client.queue.empty():
            messages.append(client.queue.get_nowait())
        assert messages and all(m.get("type") != "resync_required" for m in messages)

    asyncio.run(scenario())