from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from app.auth.models import User
from app.auth.service import CurrentScope
from app.chat.branches import owned
from app.chat.models import Conversation
from app.db import Database
from app.files.attachments import collect, ensure_readable
from app.files.models import Upload
from app.kb.index import retire
from app.kb.models import Document, Library, Retired

router = APIRouter(prefix='/api', tags=['个人知识库'])
BASE = '/knowledge-bases'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Name(Input):
    name: str = Field(min_length=1, max_length=100)


class Add(Input):
    file_id: UUID


class Selection(Input):
    kb_id: UUID | None


class Confirm(Input):
    confirmed: Literal[True]


def info(doc, row):
    return dict(id=doc.id, name=row.name, size=row.size, file_id=row.id, status=doc.status,
                version=doc.version, model=doc.model, error='索引构建失败，请重试' if doc.status == 'failed' else None)


async def used(db, owner):
    return int(await db.scalar(select(func.sum(Upload.size)).join(Document, Document.file_id == Upload.id)
                               .join(Library).where(Library.user_id == owner, Upload.user_id == owner)) or 0)


async def library(db, scope, key, *, lock=False):
    row = await db.get(Library, str(key), with_for_update=lock)
    if not row or row.user_id != scope.user_id:
        raise HTTPException(404, '知识库不存在')
    return row


async def check_ready(db, scope, key):
    if key:
        kb = await library(db, scope, key)
        if not await db.scalar(select(Document.id).where(Document.kb_id == kb.id, Document.version > 0)):
            raise HTTPException(409, '知识库还没有就绪文档')


@router.get(BASE)
async def listing(scope: CurrentScope, db: Database, request: Request):
    items = []
    for kb in await db.scalars(select(Library).where(Library.user_id == scope.user_id).order_by(Library.name)):
        docs = await db.execute(select(Document, Upload).join(Upload).where(
            Document.kb_id == kb.id, Upload.user_id == scope.user_id))
        rows = [info(doc, row) for doc, row in docs]
        items.append(dict(id=kb.id, name=kb.name, documents=rows, ready=any(r['version'] for r in rows)))
    return dict(items=items, used=await used(db, scope.user_id), quota=request.app.state.settings.knowledge_bytes)


@router.post(BASE, status_code=201)
async def create(data: Name, scope: CurrentScope, db: Database):
    kb = Library(user_id=scope.user_id, name=data.name)
    db.add(kb)
    await db.commit()
    return dict(id=kb.id, name=kb.name)


@router.post(BASE + '/{kb_id}')
async def rename(kb_id: UUID, data: Name, scope: CurrentScope, db: Database):
    kb = await library(db, scope, kb_id, lock=True)
    kb.name = data.name
    await db.commit()
    return dict(id=kb.id, name=kb.name)


@router.post('/conversations/{chat_id}/knowledge')
async def bind(chat_id: UUID, data: Selection, request: Request, scope: CurrentScope, db: Database):
    key = str(data.kb_id) if data.kb_id else None
    temp = request.app.state.temporary.get(scope, str(chat_id))
    chat = temp.chat if temp else await owned(db, scope, str(chat_id), lock=True)
    await check_ready(db, scope, key)
    chat.kb_id = key
    if not temp:
        await db.commit()
    return {'kb_id': key}


async def build(state, db, scope, doc, row):
    ensure_readable(row)
    index = state.knowledge
    if doc.building and doc.building != index.model:
        db.add(Retired(doc_id=doc.id, version=doc.version + 1, model=doc.building))
    doc.building, doc.status = index.model, 'indexing'
    await db.commit()  # 先提交配额，再释放数据库连接做耗时计算
    current = await index.build(scope.user_id, doc, row)
    if not current:
        raise HTTPException(404, '文档已删除')
    return info(current, row)


@router.post(BASE + '/{kb_id}/documents')
async def add(kb_id: UUID, data: Add, request: Request, scope: CurrentScope, db: Database):
    state = request.app.state
    await db.commit()
    # 所有库共享同一用户行锁，防止两笔并发请求分别看到相同的剩余配额。
    await db.get(User, scope.user_id, with_for_update=True)
    kb = await library(db, scope, kb_id, lock=True)
    row = await state.files.get(db, scope, str(data.file_id), lock=True)
    if row.backend not in ('local', 'minio'):
        raise HTTPException(409, '临时附件不入库，请在普通会话主动上传')
    if await db.scalar(select(Document.id).where(Document.kb_id == kb.id, Document.file_id == row.id)):
        raise HTTPException(409, '文件已在库中')
    if await used(db, scope.user_id) + row.size > state.settings.knowledge_bytes:
        raise HTTPException(413, '个人知识库配额不足')
    row.bound = True
    doc = Document(kb_id=kb.id, file_id=row.id)
    db.add(doc)
    return await build(state, db, scope, doc, row)


@router.post(BASE + '/{kb_id}/documents/{doc_id}/retry')
async def retry(kb_id: UUID, doc_id: UUID, request: Request, scope: CurrentScope, db: Database):
    kb = await library(db, scope, kb_id, lock=True)
    doc = await db.get(Document, str(doc_id), with_for_update=True)
    if not doc or doc.kb_id != kb.id:
        raise HTTPException(404, '文档不存在')
    if doc.status == 'indexing':
        raise HTTPException(409, '正在构建索引')
    row = await request.app.state.files.get(db, scope, doc.file_id, lock=True)
    return await build(request.app.state, db, scope, doc, row)


@router.post(BASE + '/{kb_id}/delete')
@router.post(BASE + '/{kb_id}/documents/{doc_id}/delete')
async def remove(kb_id: UUID, data: Confirm, request: Request, scope: CurrentScope, db: Database,
                 doc_id: UUID | None = None):
    state = request.app.state
    kb = await library(db, scope, kb_id, lock=True)
    query = select(Document).where(Document.kb_id == kb.id)
    if doc_id:
        query = query.where(Document.id == str(doc_id))
    docs = list(await db.scalars(query.with_for_update()))
    if doc_id and not docs:
        raise HTTPException(404, '文档不存在')
    for doc in docs:
        retire(db, doc)
        await db.delete(doc)
    await db.flush()
    if not doc_id:
        await db.delete(kb)
    detach = not doc_id or not await db.scalar(select(Document.id).where(Document.kb_id == kb.id, Document.version > 0))
    if detach:
        await db.execute(update(Conversation).where(Conversation.kb_id == kb.id,
                         Conversation.user_id == scope.user_id).values(kb_id=None))
    await db.commit()
    if detach:
        for temp in state.temporary.chats.values():
            if temp.scope.user_id == scope.user_id and temp.chat.kb_id == kb.id:
                temp.chat.kb_id = None
    await collect(db, state.files, scope.user_id)
    await state.knowledge.cleanup()
    return {'deleted': True}
