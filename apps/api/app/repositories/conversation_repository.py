from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation, ConversationMessage
from app.database.models.mission import Mission


class ConversationRepository:
    """Repository for CEO <-> Awa persisted conversations and messages."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_owner(self, owner_user_id: uuid.UUID) -> list[Conversation]:
        stmt = (
            select(Conversation)
            .where(Conversation.owner_user_id == owner_user_id)
            .order_by(Conversation.updated_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_by_id(self, conversation_id: uuid.UUID) -> Conversation | None:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_messages(self, conversation_id: uuid.UUID) -> list[ConversationMessage]:
        stmt = (
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_message_by_id(
        self, conversation_id: uuid.UUID, message_id: uuid.UUID
    ) -> ConversationMessage | None:
        stmt = select(ConversationMessage).where(
            ConversationMessage.id == message_id,
            ConversationMessage.conversation_id == conversation_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def count_messages(self, conversation_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def count_missions(self, conversation_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Mission)
            .where(Mission.conversation_id == conversation_id)
        )
        return int((await self.session.execute(stmt)).scalar_one())
