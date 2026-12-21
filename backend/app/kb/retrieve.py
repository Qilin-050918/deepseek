"""向量命中不是授权。必须先限定查询范围，命中后用新事务复核生效版本。"""
import asyncio
from dataclasses import dataclass

from sqlalchemy import select

from app.chat.models import Conversation
from app.files.models import Upload
from app.kb.models import Document, Library
from app.memory.vectors import embed


@dataclass(frozen=True)
class Source:
    title: str
    file_id: str
    locator: str
    text: str
    doc_id: str
    version: int
    kb_id: str


async def valid_sources(index, ctx, documents=None):
    documents = ctx.documents if documents is None else documents
    if not documents:
        return True
    kb_id = documents[0].kb_id
    live = await current(index, ctx, kb_id)
    return all(hit.kb_id == kb_id and hit.doc_id in live and live[hit.doc_id][0].version == hit.version
               for hit in documents)


async def current(index, ctx, kb_id):
    owner = ctx.scope.user_id
    async with index.state.sessions() as db:
        if ctx.temporary:
            temp = index.state.temporary.get(ctx.scope, ctx.chat.id)
            if not temp or temp.chat.kb_id != kb_id:
                return {}
        else:
            bound = await db.scalar(select(Conversation.kb_id).where(Conversation.id == ctx.chat.id,
                Conversation.user_id == owner, Conversation.deleted_at.is_(None)))
            if bound != kb_id:
                return {}
        rows = await db.execute(select(Document, Upload).join(Library, Library.id == Document.kb_id)
            .join(Upload, Upload.id == Document.file_id).where(Library.user_id == owner, Library.id == kb_id,
            Document.version > 0, Upload.status == 'ready', Upload.user_id == owner))
        return {doc.id: (doc, row) for doc, row in rows}


def candidates(index, model, query, owner, kb_id, docs):
    # 旧模型仍能服务已激活版本。绝不把新维度的向量传给旧集合。
    if model == index.model:
        encoder = index.embed
    elif model == 'local-char-1024-v1':
        encoder = embed
    else:
        return []
    collection = index.collection(model)
    by_version = {}
    for doc, _ in docs.values():
        if doc.model == model:
            by_version.setdefault(doc.version, []).append(doc.id)
    groups = [{'$and': [{'version': version}, {'doc': {'$in': keys}}]} for version, keys in by_version.items()]
    active = groups[0] if len(groups) == 1 else {'$or': groups}
    result = collection.query(query_embeddings=encoder([query]), n_results=40,
        where={'$and': [{'owner': owner}, {'kb': kb_id}, {'model': model}, active]},
        include=['metadatas', 'documents', 'distances'])
    # 本地字符哈希会碰撞；命中至少一个真实的相邻字符对，单字查询直接查原文。
    normalized = ''.join(query.casefold().split())
    terms = {normalized[i:i+2] for i in range(len(normalized)-1)} or {normalized}
    def matches(text):
        if model != 'local-char-1024-v1':
            return True
        value = ''.join(text.casefold().split())
        return any(term in value for term in terms)
    return [(meta, text, distance) for meta, text, distance in zip(result['metadatas'][0],
        result['documents'][0], result['distances'][0]) if distance < 1.9 and matches(text)]


async def retrieve(index, ctx, query: str) -> list[Source]:
    kb_id, owner = ctx.chat.kb_id, ctx.scope.user_id
    if not kb_id or not query.strip() or ctx.cancelled.is_set():
        return []
    docs = await current(index, ctx, kb_id)
    matches = []
    for model in {doc.model for doc, _ in docs.values()}:
        matches.extend(await asyncio.to_thread(candidates, index, model, query[:1000], owner, kb_id, docs))
    if not matches or ctx.cancelled.is_set():
        return []
    docs = await current(index, ctx, kb_id)
    hits = []
    for meta, text, _ in sorted(matches, key=lambda item: item[2]):
        if meta.get('owner') != owner or meta.get('kb') != kb_id or meta.get('doc') not in docs:
            continue
        doc, row = docs[meta['doc']]
        if (doc.model, doc.version) != (meta.get('model'), meta.get('version')):
            continue
        hits.append(Source(row.name, row.id, meta['locator'], text, doc.id, doc.version, kb_id))
    if index.rerank and hits:
        hits = await asyncio.to_thread(index.rerank, query, hits)
    return hits[:5]
