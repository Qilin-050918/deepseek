from uuid import UUID

from fastapi import APIRouter, Request

from app.auth.service import CurrentScope
from app.chat import branches, service, trash
from app.chat.types import Chat, Fork, NewChat, Removal, Selection
from app.db import Database

router = APIRouter(prefix='/api/conversations', tags=['私有会话'])


@router.post('', status_code=201)
async def create(scope: CurrentScope, db: Database, data: NewChat, request: Request) -> Chat:
    if data.temporary:
        return request.app.state.temporary.create(scope)
    return await service.create_chat(db, scope, data)


@router.post('/{chat_id}/close')
async def close(chat_id: UUID, scope: CurrentScope, request: Request):
    request.app.state.temporary.close(scope, str(chat_id))
    return {'closed': True}


@router.get('/{chat_id}')
async def read(chat_id: UUID, scope: CurrentScope, db: Database) -> Chat:
    return await service.owned_chat(db, scope, str(chat_id))


@router.get('/{chat_id}/history')
async def history(chat_id: UUID, scope: CurrentScope, db: Database):
    return await branches.history(db, scope, str(chat_id))


@router.post('/{chat_id}/fork', status_code=201)
async def fork(chat_id: UUID, data: Fork, scope: CurrentScope, db: Database):
    return await branches.fork(db, scope, str(chat_id), data)


@router.post('/{chat_id}/select')
async def select_version(chat_id: UUID, data: Selection, scope: CurrentScope, db: Database):
    return await branches.select_version(db, scope, str(chat_id), str(data.version_id))


@router.post('/{chat_id}/remove-path')
async def remove_path(chat_id: UUID, data: Removal, scope: CurrentScope, db: Database):
    return await branches.remove_path(db, scope, str(chat_id), data)


@router.post('/{chat_id}/trash')
async def discard(chat_id: UUID, scope: CurrentScope, db: Database):
    return await trash.move(db, scope, str(chat_id))


@router.post('/{chat_id}/restore')
async def restore(chat_id: UUID, scope: CurrentScope, db: Database):
    return await trash.move(db, scope, str(chat_id), restore=True)
