import asyncio
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.formparsers import MultiPartException, MultiPartParser

from app.auth.service import CurrentScope
from app.chat.service import owned_chat
from app.chat.trash import utcnow
from app.db import Database
from app.files.limits import Batch, validate
from app.files.models import Upload
from app.files.storage import PrivateFile, on_disk

router = APIRouter(prefix='/api/files', tags=['私有文件'])


def public(row):
    return dict(id=row.id, name=row.name, size=row.size, status=row.status, error=row.error)


async def multipart(request, settings):
    async def stream():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            # 给 multipart 头和边界留空间，文件本身另外精确计数。
            if size > settings.batch_bytes + 65536:
                raise MultiPartException('batch limit')
            yield chunk
    try:
        return await MultiPartParser(request.headers, stream(), max_files=settings.batch_count,
                                     max_fields=0).parse()
    except MultiPartException as exc:
        if 'Too many files' in exc.message or exc.message == 'batch limit':
            raise HTTPException(413, '文件数量或批次大小超限') from None
        raise HTTPException(422, '上传表单无效') from None


@router.get('/frame-model')
async def frame_model_info(request: Request, scope: CurrentScope):
    state = request.app.state
    return {'model': state.settings.verified_vision_model if state.vision else None}


@router.post('', status_code=202)
async def upload(request: Request, scope: CurrentScope, db: Database,
                 chat_id: UUID | None = None, frame_model: str | None = None):
    state = request.app.state
    jobs = state.files
    if frame_model and (not state.vision or frame_model != state.settings.verified_vision_model):
        raise HTTPException(409, '视觉模型已变化，请重新确认')
    chat = str(chat_id) if chat_id else None
    temp = state.temporary.get(scope, chat) if chat else None
    if chat and not temp:
        await owned_chat(db, scope, chat)
    batch = Batch(state.settings)
    rows = []
    form = await multipart(request, state.settings)
    try:
        if not form or set(form) != {'files'}:
            raise HTTPException(422, '请选择文件')
        for file in form.getlist('files'):
            row = Upload(id=str(uuid4()), user_id=scope.user_id, chat_id=chat, created_at=utcnow(),
                         name=file.filename, key=jobs.store.key(), status='queued', bound=False,
                         backend='temporary' if temp else state.settings.write_backend)
            rows.append(row)
            store = jobs.storage(row)
            await store.put(row.key, batch.chunks(file))
            row.size = batch.current
            await on_disk(store, row.key, validate, row.name, state.settings)
        if temp:
            if state.temporary.get(scope, chat) is not temp:
                raise HTTPException(404, '临时会话已关闭')
            jobs.local.update({row.id: row for row in rows})
        else:
            db.add_all(rows)
            await db.commit()
    except BaseException:
        for row in rows:
            await jobs.remove(row)
        raise
    finally:
        await form.close()
    for row in rows:
        jobs.enqueue(row, frame_model if row.name.lower().endswith(('.mp4', '.mov')) else None)
    return {'items': [public(row) for row in rows]}


@router.get('/{file_id}')
async def status(file_id: UUID, request: Request, scope: CurrentScope, db: Database):
    return public(await request.app.state.files.get(db, scope, str(file_id)))


@router.get('/{file_id}/download')
@router.get('/{file_id}/preview')
async def download(file_id: UUID, request: Request, scope: CurrentScope, db: Database):
    jobs = request.app.state.files
    row = await jobs.get(db, scope, str(file_id))
    if row.status != 'ready':
        raise HTTPException(409, '文件尚未就绪')
    preview = request.url.path.endswith('/preview')
    mime = 'application/octet-stream'
    if preview:
        from pathlib import Path
        from fastapi.responses import PlainTextResponse
        from app.files.attachments import read_segments
        from app.files.limits import OFFICE
        media = {'.wav':'audio/wav', '.mp3':'audio/mpeg', '.m4a':'audio/mp4', '.mp4':'video/mp4', '.mov':'video/quicktime'}
        if mime := media.get(Path(row.name).suffix.lower()):
            return PrivateFile(jobs.storage(row), row.key, media_type=mime,
                headers={'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})
        if Path(row.name).suffix.lower() in (*OFFICE, '.zip'):
            def preview_text():
                return '\n'.join(f'{part.locator}：{part.text}' for part in read_segments(jobs, row))
            return PlainTextResponse(await asyncio.to_thread(preview_text), headers={
                'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                'Content-Security-Policy': "sandbox; default-src 'none'"})
        mime = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp',
                'pdf': 'application/pdf'}.get(row.name.rsplit('.', 1)[-1].lower(), 'text/plain')
    mode = 'inline' if preview else 'attachment'
    return StreamingResponse(jobs.storage(row).open(row.key), media_type=mime, headers={
        'Content-Disposition': f"{mode}; filename*=UTF-8''{quote(row.name)}", 'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "sandbox; default-src 'none'"})


@router.post('/{file_id}/cancel')
@router.post('/{file_id}/retry')
async def change(file_id: UUID, request: Request, scope: CurrentScope, db: Database):
    jobs = request.app.state.files
    row = await jobs.get(db, scope, str(file_id), lock=True)
    retry = request.url.path.endswith('/retry')
    if row.status not in (['failed'] if retry else ['queued', 'running']):
        raise HTTPException(409, '当前状态无法执行此操作')
    row.status, row.error = ('queued' if retry else 'cancelled'), None
    await db.commit()
    if retry:
        jobs.enqueue(row)
    else:
        if worker := jobs.workers.get(row.id):
            worker.cancel()
            if child := worker.process:
                await asyncio.to_thread(child.wait)
        await jobs.remove(row)
    return public(row)
