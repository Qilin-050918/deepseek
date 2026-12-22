"""向量命中不是授权。必须先限定查询范围，命中后用新事务复核生效版本。"""
import asyncio
from dataclasses import dataclass
from heapq import nsmallest
from math import dist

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


def exact_rows(collection, where, vector, cancelled):
    # get 按存储顺序分页，不按相似度排序。逐页复算平方 L2，避免一次加载全库向量。
    offset, page_size = 0, 40
    while not cancelled.is_set():
        page = collection.get(where=where, offset=offset, limit=page_size,
                              include=['metadatas', 'documents', 'embeddings'])
        if not page['ids']:
            return
        for meta, text, embedding in zip(page['metadatas'], page['documents'], page['embeddings']):
            yield meta, text, dist(vector, embedding) ** 2
        if len(page['ids']) < page_size:
            return
        offset += page_size


def candidates(index, model, query, owner, kb_id, docs, cancelled):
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
    where = {'$and': [{'owner': owner}, {'kb': kb_id}, {'model': model}, active]}
    vectors = encoder([query])
    limit = 40
    result = collection.query(query_embeddings=vectors, n_results=limit, where=where,
        include=['metadatas', 'documents', 'distances'])
    if result['ids'][0]:
        rows = zip(result['metadatas'][0], result['documents'][0], result['distances'][0])
    else:
        rows = exact_rows(collection, where, vectors[0], cancelled)
    # 本地字符哈希会碰撞；命中至少一个真实的相邻字符对，单字查询直接查原文。
    normalized = ''.join(query.casefold().split())
    terms = {normalized[i:i+2] for i in range(len(normalized)-1)} or {normalized}
    def matches(text):
        if model != 'local-char-1024-v1':
            return True
        value = ''.join(text.casefold().split())
        return any(term in value for term in terms)
    relevant = (row for row in rows if row[2] < 1.9 and matches(row[1]))
    return nsmallest(limit, relevant, key=lambda row: row[2])


async def retrieve(index, ctx, query: str) -> list[Source]:
    kb_id, owner = ctx.chat.kb_id, ctx.scope.user_id
    if not kb_id or not query.strip() or ctx.cancelled.is_set():
        return []
    docs = await current(index, ctx, kb_id)
    for attempt in range(2):
        if not docs or ctx.cancelled.is_set():
            return []
        matches = []
        for model in {doc.model for doc, _ in docs.values()}:
            matches.extend(await asyncio.to_thread(
                candidates, index, model, query[:1000], owner, kb_id, docs, ctx.cancelled))
        if ctx.cancelled.is_set():
            return []
        # 并发清理可能让未读段落前移或让旧版本占满候选。即使零命中，也要复核并至多重查一次。
        previous, docs = docs, await current(index, ctx, kb_id)
        if attempt or all(key in docs and docs[key][0].version == doc.version
                          for key, (doc, _) in previous.items()):
            break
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
