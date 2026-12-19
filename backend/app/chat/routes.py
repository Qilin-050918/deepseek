from uuid import UUID

from fastapi import APIRouter

from app.auth.service import CurrentScope
from app.chat import service
from app.chat.types import Chat, NewChat
from app.db import Database

router = APIRouter(prefix='/api/conversations', tags=['私有会话'])


@router.post('', status_code=201)
async def create(scope: CurrentScope, db: Database, data: NewChat) -> Chat:
    return await service.create_chat(db, scope, data)


@router.get('/{chat_id}')
async def read(chat_id: UUID, scope: CurrentScope, db: Database) -> Chat:
    return await service.owned_chat(db, scope, str(chat_id))
