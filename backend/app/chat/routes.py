from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from app.auth.service import CurrentScope
from app.chat import actions, branches, catalog, service, trash
from app.chat.export import export_path
from app.chat.types import Chat, Fork, NewChat, Removal, Selection
from app.db import Database

router = APIRouter(prefix='/api/conversations', tags=['私有会话'])


@router.post('', status_code=201)
async def create(scope: CurrentScope, db: Database, data: NewChat, request: Request) -> Chat:
    if data.temporary:
        return request.app.state.temporary.create(scope, data.mode)
    return await service.create_chat(db, scope, data)


@router.get('')
async def list_chats(scope: CurrentScope, db: Database, q: str = Query('', max_length=100),
                     folder: str = Query('', max_length=80), cursor: str = Query('', max_length=36),
                     limit: int = Query(30, ge=1, le=100),
                     view: Literal['normal', 'archive', 'favorites', 'trash'] = 'normal'):
    return await catalog.list_chats(db, scope, q.strip(), cursor, limit, view, folder.strip())


@router.post('/batch-trash')
async def batch_remove(data: catalog.Batch, scope: CurrentScope, db: Database):
    return await catalog.discard(db, scope, data.ids)


@router.post('/empty')
async def clear_trash(data: catalog.Empty, scope: CurrentScope, db: Database, request: Request):
    from app.files.attachments import collect
    result = await catalog.empty(db, scope)
    await collect(db, request.app.state.files, scope.user_id)
    return result


@router.post('/{chat_id}/update')
async def update_chat(chat_id: UUID, data: catalog.Changes, scope: CurrentScope, db: Database, request: Request):
    return await catalog.update_chat(db, scope, str(chat_id), data, request.app.state.catalog)


@router.get('/{chat_id}/export/{kind}')
async def export(chat_id: UUID, kind: Literal['md', 'json', 'pdf'], scope: CurrentScope, db: Database, request: Request):
    formats = {'md': 'text/markdown', 'json': 'application/json', 'pdf': 'application/pdf'}
    content = await export_path(db, scope, str(chat_id), kind, request.app.state.settings.pdf_font)
    return Response(content, media_type=formats[kind], headers={'Cache-Control': 'no-store',
                    'Content-Disposition': f'attachment; filename="chat-{chat_id}.{kind}"'})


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
async def fork(chat_id: UUID, data: Fork, scope: CurrentScope, db: Database, request: Request):
    return await branches.fork(db, scope, str(chat_id), data, request.app.state.files)


@router.post('/{chat_id}/select')
async def select_version(chat_id: UUID, data: Selection, scope: CurrentScope, db: Database):
    return await branches.select_version(db, scope, str(chat_id), str(data.version_id))


@router.post('/{chat_id}/remove-path')
async def remove_path(chat_id: UUID, data: Removal, scope: CurrentScope, db: Database, request: Request):
    from app.files.attachments import collect
    result = await branches.remove_path(db, scope, str(chat_id), data)
    if data.expected is not None:
        await collect(db, request.app.state.files, scope.user_id)
    return result


@router.post('/{chat_id}/trash')
async def discard(chat_id: UUID, scope: CurrentScope, db: Database):
    return await trash.move(db, scope, str(chat_id))


@router.post('/{chat_id}/restore')
async def restore(chat_id: UUID, scope: CurrentScope, db: Database):
    return await trash.move(db, scope, str(chat_id), restore=True)


@router.post('/{chat_id}/feedback/{version_id}')
async def feedback(chat_id: UUID, version_id: UUID, change: actions.Change, scope: CurrentScope, db: Database):
    chat = await branches.owned(db, scope, str(chat_id), lock=True)
    return await actions.apply(db, chat, str(version_id), change)
