from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from app.auth.service import CurrentScope
from app.db import Database
from app.runs import compare, service, stream
from app.runs.types import RunInput

router = APIRouter(prefix='/api', tags=['消息运行'])


def public(item, run_id):
    return {k: v for k, v in item.runs[run_id][1].items() if k != 'terminal'}


@router.get('/conversations/{chat_id}/runs/by-request/{request_id}')
async def lookup(chat_id: UUID, request_id: UUID, scope: CurrentScope, db: Database, request: Request):
    if item := request.app.state.temporary.get(scope, str(chat_id)):
        for run, _ in item.runs.values():
            if run.request_id == str(request_id):
                return public(item, run.id)
        raise HTTPException(404, '运行不存在')
    return await service.snapshot(db, await service.by_request(db, scope, str(chat_id), str(request_id)))


@router.get('/runs/{run_id}')
async def read(run_id: UUID, scope: CurrentScope, db: Database, request: Request):
    if item := request.app.state.temporary.find(scope, str(run_id)):
        return public(item, str(run_id))
    return await service.snapshot(db, await service.owned_run(db, scope, str(run_id)))


@router.post('/runs/{run_id}/cancel')
async def cancel(run_id: UUID, scope: CurrentScope, db: Database, request: Request):
    state = request.app.state
    if item := state.temporary.find(scope, str(run_id)):
        item.record(str(run_id), 'run.cancelled', {})
        if stop := state.stops.get(str(run_id)):
            stop.set()
        return public(item, str(run_id))
    run = await service.owned_run(db, scope, str(run_id))
    await db.commit()
    await stream.record(state.sessions, run.id, 'run.cancelled', {})
    if stop := state.stops.get(run.id):
        stop.set()
    await state.cache.cancel(run.id)
    await db.refresh(run)
    return await service.snapshot(db, run)


@router.post('/conversations/{chat_id}/runs')
async def send(chat_id: UUID, body: RunInput, scope: CurrentScope, db: Database, request: Request):
    state = request.app.state
    from app.media.images import validate_request
    if len(body.models) == 2 and (not body.compare_confirmed or body.output != 'text' or body.regenerate_id
                                  or body.continue_id or len(set(body.models)) != 2):
        raise HTTPException(422, '对比须确认两路调用、选择不同模型并提交新的文本问题')
    validate_request(body, state.painter)
    if item := state.temporary.get(scope, str(chat_id)):
        await db.commit()
        from app.files.attachments import check_temporary
        from app.kb.routes import check_ready
        check_temporary(state.files, item, body.attachment_ids)
        key = (str(body.kb_id) if body.kb_id else None) if 'kb_id' in body.model_fields_set else item.chat.kb_id
        await check_ready(db, scope, key)
        if state.temporary.get(scope, str(chat_id)) is not item:
            raise HTTPException(404, '临时会话已关闭')
        run, existing = item.begin(body, state.catalog)
        if not existing:
            item.chat.kb_id = key
        if existing:
            return public(item, run.id)
        return stream.RunResponse(state, scope, run, item)
    run, created = await service.begin(db, scope, str(chat_id), body, state.catalog)
    if not created:
        return await service.snapshot(db, run)
    return stream.RunResponse(state, scope, run)


@router.post('/runs/{run_id}/adopt/{candidate_id}')
async def adopt(run_id: UUID, candidate_id: UUID, scope: CurrentScope, db: Database, request: Request):
    if item := request.app.state.temporary.find(scope, str(run_id)):
        compare.adopt_temporary(item, str(run_id), str(candidate_id))
        return public(item, str(run_id))
    run = await service.owned_run(db, scope, str(run_id))
    return await compare.adopt(db, scope, run, str(candidate_id))
