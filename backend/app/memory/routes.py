from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.auth.service import CurrentScope
from app.db import Database
from app.memory import service
from app.memory.models import Memory

router = APIRouter(prefix='/api/memories', tags=['本人长期记忆'])


class Confirm(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmed: Literal[True]


class Save(Confirm):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


@router.get('')
async def listing(scope: CurrentScope, db: Database):
    rows = list(await db.scalars(select(Memory).where(Memory.user_id == scope.user_id).order_by(Memory.id)))
    return {'items': [{'id': r.id, 'text': r.text} for r in rows if r.text is not None],
            'pending': sum(r.pending for r in rows)}


@router.post('', status_code=201)
async def create(data: Save, request: Request, scope: CurrentScope, db: Database):
    return await service.change(db, request.app.state.vectors, scope, data.text)


@router.post('/recall')
async def recall(data: Query, request: Request, scope: CurrentScope, db: Database):
    return {'items': await service.recall(db, request.app.state.vectors, scope, data.query,
                                           cache=request.app.state.cache)}


@router.post('/sync')
async def sync(request: Request, scope: CurrentScope, db: Database):
    keys = list(await db.scalars(select(Memory.id).where(Memory.user_id == scope.user_id, Memory.pending)))
    pending = 0
    for key in keys:
        if not await service.sync_one(db, request.app.state.vectors, scope.user_id, key):
            pending += 1
    return {'pending': pending}


@router.post('/{key}')
async def edit(key: UUID, data: Save, request: Request, scope: CurrentScope, db: Database):
    return await service.change(db, request.app.state.vectors, scope, data.text, str(key))


@router.post('/{key}/delete')
async def remove(key: UUID, data: Confirm, request: Request, scope: CurrentScope, db: Database):
    return await service.change(db, request.app.state.vectors, scope, None, str(key))
