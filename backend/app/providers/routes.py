from fastapi import APIRouter, Request

from app.auth.service import CurrentScope
from app.providers.types import ModelInfo

router = APIRouter(prefix='/api/models', tags=['模型能力'])


@router.get('')
async def models(request: Request, scope: CurrentScope) -> dict[str, list[ModelInfo]]:
    return {'models': request.app.state.catalog.public_models()}
