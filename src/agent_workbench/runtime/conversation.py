from __future__ import annotations

from pathlib import Path

from pydantic_ai.conversation import Conversation
from pydantic_ai_harness.conversation_store import SqliteConversationStore


class ConversationManager:
    """Thin wrapper over the official SQLite conversation store.

    Model history (including tool calls/results) is stored by Pydantic AI's
    ConversationStore so we do not re-implement message serialization or
    branch/usage bookkeeping.
    """

    def __init__(self, database: str | Path):
        self.store = SqliteConversationStore(database=database)

    async def load(self, session_id: str) -> Conversation:
        conversation = await self.store.load(session_id)
        if conversation is None:
            conversation = Conversation(conversation_id=session_id)
        return conversation

    async def save(self, result) -> None:
        await self.store.save(result)

    async def reset(self, session_id: str) -> None:
        await self.store.delete(session_id)
