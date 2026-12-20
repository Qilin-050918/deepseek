from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete

from app.chat.branches import owned
from app.chat.models import Conversation


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def move(db, scope, chat_id, *, restore=False):
    chat = await owned(db, scope, chat_id, lock=True, trashed=restore)
    if restore and chat.deleted_at <= utcnow() - timedelta(days=30):
        raise HTTPException(404, '会话已过期')
    chat.deleted_at = None if restore else utcnow()
    await db.commit()
    return {'id': chat.id, 'trashed': not restore}


async def purge_due(db, now: datetime, owner: str | None):
    stmt = delete(Conversation).where(Conversation.deleted_at <= now - timedelta(days=30))
    if owner is not None:
        stmt = stmt.where(Conversation.user_id == owner)
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount
