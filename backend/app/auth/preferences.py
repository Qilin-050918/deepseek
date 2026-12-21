from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.auth.models import User
from app.auth.service import CurrentScope
from app.db import Database

router = APIRouter(prefix='/api/preferences', tags=['账号设置'])


class Preferences(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_max_length=128)
    theme: Literal['light','dark','system'] = 'system'
    accent: Literal['blue','teal','purple'] = 'blue'
    font_size: Literal[14,16,18,20] = 16
    width: Literal[640,736,920,1120] = 736
    layout: Literal['bubble','document'] = 'bubble'
    code_theme: Literal['light','dark'] = 'dark'
    shortcut: Literal['enter','ctrl-enter'] = 'ctrl-enter'
    auto_scroll: bool = True
    trace_open: bool = False
    default_model: str = ''
    effort: Literal['auto','off','on','low','medium','high'] = 'auto'


@router.get('')
async def read(scope: CurrentScope, db: Database) -> Preferences:
    user = await db.get(User, scope.user_id)
    return Preferences.model_validate(user.preferences or {})


@router.patch('')
async def save(scope: CurrentScope, db: Database, patch: Preferences, request: Request) -> Preferences:
    await db.commit()
    user = await db.scalar(select(User).where(User.id == scope.user_id).with_for_update().execution_options(populate_existing=True))
    if not user:
        raise HTTPException(404, '账号不存在')
    fields = patch.model_dump(exclude_unset=True)
    data = Preferences.model_validate({**(user.preferences or {}), **fields})
    if {'default_model','effort'} & fields.keys():
        catalog = request.app.state.catalog
        model = catalog.models.get(data.default_model)
        if data.default_model:
            if not model or catalog.unavailable_reason(model) or data.effort not in model.efforts:
                raise HTTPException(422, '默认模型或思考档位不可用')
        elif data.effort != 'auto':
            raise HTTPException(422, '请先选择默认模型')
    user.preferences = data.model_dump()
    await db.commit()
    return data
