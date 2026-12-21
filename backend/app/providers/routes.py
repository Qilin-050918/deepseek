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
        route = request.app.state.catalog.for_chat(**selection.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    result = {'answer': route.alias, 'router': route.router_alias, 'effort': route.effort}
    # 普通预检没有草稿。自动档启用或关闭思考时，决策分工可能变化。
    if selection.effort == 'auto' and not selection.text and not selection.needs_tools:
        catalog = request.app.state.catalog
        for effort in catalog.models[selection.alias].efforts:
            other = catalog.for_chat(selection.alias, effort)
            if other.use_tools and other.router_alias != route.router_alias:
                result['alternate_router'] = other.router_alias
                break
    if getattr(request.app.state, 'vision', None):
        result['vision_model'] = request.app.state.settings.verified_vision_model or '离线视觉演示'
    return result
