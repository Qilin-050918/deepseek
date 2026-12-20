from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.types import Scope
from app.chat.models import Conversation
from app.chat.types import Chat, NewChat


async def create_chat(db: AsyncSession, scope: Scope, data: NewChat) -> Chat:
    row = Conversation(user_id=scope.user_id, mode=data.mode)
    db.add(row)
    await db.commit()
    return Chat.model_validate(row)


async def owned_chat(db: AsyncSession, scope: Scope, chat_id: str) -> Chat:
    row = await db.scalar(select(Conversation).where(
        Conversation.id == chat_id, Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None),
    ))
    if not row:
        raise HTTPException(404, '会话不存在')
    return Chat.model_validate(row)
