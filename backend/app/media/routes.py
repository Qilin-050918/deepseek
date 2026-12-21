from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.auth.service import CurrentScope
from app.db import Database
from app.media.models import Artwork

router = APIRouter(prefix='/api/images', tags=['绘画与作品'])


@router.get('')
async def gallery(request: Request, scope: CurrentScope, db: Database, temporary: bool = False):
    painter = request.app.state.painter
    items = []
    if not temporary:
        rows = await db.scalars(select(Artwork).where(Artwork.user_id == scope.user_id)
                                .order_by(Artwork.created_at.desc(), Artwork.id.desc()))
        items = [dict(id=row.id, created_at=row.created_at, model=row.model, simulated=row.simulated) for row in rows]
    return dict(items=items, model=painter.name if painter else None, sizes=painter.sizes if painter else [],
                simulated=bool(painter and painter.simulated))


@router.get('/{image_id}/{action}')
async def image(image_id: UUID, action: Literal['preview','download'], request: Request,
                scope: CurrentScope, db: Database):
    files = request.app.state.files
    entry = files.artworks.get(str(image_id))
    if entry:
        chat_id, row = entry
        if not request.app.state.temporary.get(scope, chat_id):
            raise HTTPException(404, '图片不存在')
    else:
        row = await db.get(Artwork, str(image_id))
    if not row or row.user_id != scope.user_id:
        raise HTTPException(404, '图片不存在')
    path = files.storage(row).path(row.key)
    if not path.is_file():
        raise HTTPException(404, '作品原件不可用')
    return FileResponse(path, media_type=row.mime, filename=f"{row.id}.{row.mime.split('/')[1]}",
        content_disposition_type='inline' if action == 'preview' else 'attachment',
        headers={'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})
