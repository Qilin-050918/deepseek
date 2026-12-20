from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.types import Scope
from app.chat.models import Conversation, Message, MessageVersion
from app.providers.types import Message as ModelMessage


async def path(db: AsyncSession, scope: Scope, chat_id: str, head_id: str | None) -> list[ModelMessage]:
    """只沿本人的当前父链回溯，不把失败的分支拼到提示词里。"""
    result: list[ModelMessage] = []
    seen = set()
    while head_id:
        row = (await db.execute(select(MessageVersion, Message.role)
            .join(Message, Message.id == MessageVersion.message_id)
            .join(Conversation, Conversation.id == Message.chat_id)
            .where(Conversation.id == chat_id, Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None),
                   MessageVersion.id == head_id, MessageVersion.status == 'completed'))).one_or_none()
        if not row or head_id in seen:
            raise HTTPException(409, '会话版本不可用，请刷新')
        seen.add(head_id)
        version, role = row
        result.append({'role': role, 'content': version.text})
        head_id = version.parent_id
    return result[::-1]
