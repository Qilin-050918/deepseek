from fastapi import APIRouter, HTTPException, Request

from app.auth.service import CurrentScope
from app.providers.types import ModelInfo, ModelSelection

router = APIRouter(prefix='/api/models', tags=['模型能力'])


@router.get('')
async def models(request: Request, scope: CurrentScope) -> dict[str, list[ModelInfo]]:
    return {'models': request.app.state.catalog.public_models()}


@router.post('/resolve')
async def resolve(request: Request, scope: CurrentScope, selection: ModelSelection) -> dict[str, str]:
    """只在本机预检选择，不生成回答，不向供应商发送消息。"""
    try:
        route = request.app.state.catalog.resolve(**selection.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {'answer': route.alias, 'router': route.router_alias, 'effort': route.effort}
