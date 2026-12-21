from datetime import timedelta, timezone
import re
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, delete, or_, select

from app.chat.branches import owned
from app.chat.models import Conversation, Message, MessageVersion
from app.chat.trash import utcnow
from app.runs.models import Run


class Changes(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    folder: str | None = Field(default=None, max_length=80)
    effort: Literal['auto','off','on','low','medium','high'] | None = None
    model_alias: str | None = Field(default=None, max_length=128)
    pinned: bool | None = None
    favorite: bool | None = None
    archived: bool | None = None


class Batch(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=200)


class Empty(BaseModel):
    confirmed: Literal[True]


def make_title(text):
    return re.split(r'[。！？\n]', text.strip(), maxsplit=1)[0][:32]


def title_for(text):
    try:
        title = make_title(text)
    except Exception:
        title = ''
    return title or ' '.join(text.split())[:32] or '新对话'


def public(chat):
    return {'id': chat.id, 'mode': chat.mode, 'title': chat.title or '新对话', 'folder': chat.folder,
            'created_at': chat.created_at.replace(tzinfo=timezone.utc).isoformat(),
            'pinned': chat.pinned, 'favorite': chat.favorite, 'archived': chat.archived,
            'model_alias': chat.model_alias, 'effort': chat.effort}


async def list_chats(db, scope, query, cursor, limit, view, folder):
    c = Conversation
    stmt = select(c).where(c.user_id == scope.user_id,
                           c.deleted_at.is_not(None) if view == 'trash' else c.deleted_at.is_(None))
    if view == 'trash':
        stmt = stmt.where(c.deleted_at > utcnow() - timedelta(days=30))
    if view == 'favorites':
        stmt = stmt.where(c.favorite)
    elif view != 'trash':
        stmt = stmt.where(c.archived == (view == 'archive'))
    if folder:
        stmt = stmt.where(c.folder == folder)
    if query:
        matches = select(Message.id).join(MessageVersion, MessageVersion.message_id == Message.id).where(
            Message.chat_id == c.id, MessageVersion.status == 'completed',
            MessageVersion.text.contains(query, autoescape=True)).exists()
        stmt = stmt.where(or_(c.title.contains(query, autoescape=True), matches))
    if cursor:
        anchor = await db.scalar(select(c).where(c.user_id == scope.user_id, c.id == cursor))
        if not anchor:
            raise HTTPException(400, '分页位置已失效，请刷新')
        older = or_(c.created_at < anchor.created_at,
                    and_(c.created_at == anchor.created_at, c.id < anchor.id))
        stmt = stmt.where(or_(c.pinned.is_(False), older) if anchor.pinned else and_(c.pinned.is_(False), older))
    rows = list(await db.scalars(stmt.order_by(c.pinned.desc(), c.created_at.desc(), c.id.desc()).limit(limit + 1)))
    return {'items': [public(c) for c in rows[:limit]], 'next_cursor': rows[limit - 1].id if len(rows) > limit else None}


async def update_chat(db, scope, chat_id, changes, models):
    chat = await owned(db, scope, chat_id, lock=True)
    if changes.model_alias:
        model = models.models.get(changes.model_alias)
        if model is None or models.unavailable_reason(model):
            raise HTTPException(422, '绑定模型不可用')
    if changes.model_alias is not None:
        chat.effort = None
    if changes.effort:
        alias = changes.model_alias if changes.model_alias is not None else chat.model_alias
        model = models.models.get(alias)
        if not model or models.unavailable_reason(model) or changes.effort not in model.efforts:
            raise HTTPException(422, '请为会话选择可用的模型与思考档位')
    for key, value in changes.model_dump(exclude_none=True).items():
        setattr(chat, key, None if value == '' else value)
    await db.commit()
    return public(chat)


async def discard(db, scope, ids):
    await db.commit()
    keys = set(map(str, ids))
    rows = list(await db.scalars(select(Conversation).where(Conversation.id.in_(keys),
        Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None)).order_by(Conversation.id).with_for_update()))
    if len(rows) != len(keys):
        raise HTTPException(404, '会话不存在')
    if await db.scalar(select(Run.id).where(Run.chat_id.in_(keys), Run.status == 'running')):
        raise HTTPException(409, '请先停止生成')
    for chat in rows:
        chat.deleted_at = utcnow()
    await db.commit()
    return {'removed_ids': sorted(keys)}


async def empty(db, scope):
    result = await db.execute(delete(Conversation).where(Conversation.user_id == scope.user_id,
                                                        Conversation.deleted_at.is_not(None)))
    await db.commit()
    return {'removed': result.rowcount}
