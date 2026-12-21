from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select

from app.chat.models import Feedback, Message, MessageVersion
from app.runs.models import Candidate, Run


class Change(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reaction: Literal['up', 'down'] | None = None
    favorite: StrictBool = False


def public(row):
    return {'reaction': row.reaction if row else None, 'favorite': bool(row and row.favorite)}


async def apply(db, chat, version_id, change):
    version = await db.scalar(select(MessageVersion).join(Message).join(Run, Run.id == Message.run_id).where(
        Message.chat_id == chat.id, Message.role == 'assistant', Run.status == 'completed',
        MessageVersion.id == version_id, MessageVersion.status == 'completed'))
    if not version:
        raise HTTPException(404, '回答不存在')
    row = await db.get(Feedback, (chat.user_id, version_id))
    if not row:
        row = Feedback(user_id=chat.user_id, version_id=version_id)
        db.add(row)
    for key, value in change.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    await db.commit()
    return public(row)


def check_prefix(previous, payload, text):
    if not previous or previous.status not in ('cancelled','interrupted','failed') or not text.strip():
        raise HTTPException(409, '没有可续写的残片')
    if (len(previous.body['models']) != 1 or len(payload['models']) != 1 or
            any(previous.body.get(k) != payload.get(k) for k in ('parent_id','regenerate_id','text','attachment_ids'))
            or previous.body['output'] != 'text' or payload['output'] != 'text'):
        raise HTTPException(409, '续写必须沿用原问题和路径')
    return text


async def prefix(db, run):
    previous = await db.scalar(select(Run).where(Run.id == run.body['continue_id'],
                               Run.chat_id == run.chat_id, Run.user_id == run.user_id))
    if not previous or previous.status == 'removed':
        raise HTTPException(404, '原回答不存在')
    text = await db.scalar(select(MessageVersion.text).join(Candidate, Candidate.version_id == MessageVersion.id)
                           .where(Candidate.run_id == previous.id))
    return check_prefix(previous, run.body, text or '')
