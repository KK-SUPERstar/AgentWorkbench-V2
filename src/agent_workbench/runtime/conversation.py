from __future__ import annotations

from pathlib import Path
from typing import Any


class ConversationManager:
    """Thin wrapper over the official SQLite conversation store.

    Model history (including tool calls/results) is stored by Pydantic AI's
    ConversationStore so we do not re-implement message serialization or
    branch/usage bookkeeping.

    The Pydantic AI conversation package pulls in a large provider graph. Keep
    it lazy so opening the GUI does not pay for it before a session executes.
    """

    def __init__(self, database: str | Path):
        self._database = Path(database)
        self._store: Any = None

    @property
    def store(self):
        if self._store is None:
            from pydantic_ai_harness.conversation_store import SqliteConversationStore

            self._store = SqliteConversationStore(database=self._database)
        return self._store

    async def load(self, session_id: str):
        from pydantic_ai.conversation import Conversation

        conversation = await self.store.load(session_id)
        if conversation is None:
            conversation = Conversation(conversation_id=session_id)
        return conversation

    async def load_bound(self, session_id: str, repo, adapter_id: str = "pydantic_ai"):
        """加载会话并登记 SDK 原生绑定（G07：native id 按 context 隔离）。"""
        conversation = await self.load(session_id)
        repo.sdk_bindings.bind(
            context_id=session_id, session_id=session_id,
            adapter_id=adapter_id, native_session_id=session_id,
        )
        return conversation

    async def save(self, result) -> None:
        await self.store.save(result)

    async def reset(self, session_id: str) -> None:
        await self.store.delete(session_id)
