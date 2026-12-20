from uuid import UUID

from fastapi import APIRouter, Request

from app.auth.service import CurrentScope
from app.db import Database
from app.runs import service, stream
from app.runs.types import RunInput

router = APIRouter(prefix='/api', tags=['消息运行'])


@router.get('/conversations/{chat_id}/runs/by-request/{request_id}')
async def lookup(chat_id: UUID, request_id: UUID, scope: CurrentScope, db: Database):
    run = await service.by_request(db, scope, str(chat_id), str(request_id))
    return await service.snapshot(db, run)


@router.get('/runs/{run_id}')
async def read(run_id: UUID, scope: CurrentScope, db: Database):
    return await service.snapshot(db, await service.owned_run(db, scope, str(run_id)))


@router.post('/runs/{run_id}/cancel')
async def cancel(run_id: UUID, scope: CurrentScope, db: Database, request: Request):
    run = await service.owned_run(db, scope, str(run_id))
    await db.commit()
    state = request.app.state
    await stream.record(state.sessions, run.id, 'run.cancelled', {})
    if stop := state.stops.get(run.id):
        stop.set()
    await db.refresh(run)
    return await service.snapshot(db, run)


@router.post('/conversations/{chat_id}/runs')
async def send(chat_id: UUID, body: RunInput, scope: CurrentScope, db: Database, request: Request):
    state = request.app.state
    run, created = await service.begin(db, scope, str(chat_id), body, state.catalog)

    if not created:
        return await service.snapshot(db, run)

    return stream.RunResponse(state, scope, run)
