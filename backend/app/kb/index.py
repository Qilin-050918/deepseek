"""原件和版本由 MySQL 决定，向量集合只做可重建的候选索引。"""
import asyncio
from hashlib import sha256
from itertools import batched

from sqlalchemy import select, update

from app.files.attachments import read_segments
from app.kb.models import Document, Retired
from app.memory.vectors import embed


def split(text: str) -> list[str]:
    chunks = []
    for start in range(0, len(text), 700):
        chunks.append(text[start:start + 800])
        if start + 800 >= len(text):
            break
    return chunks


def retire(db, doc):
    if doc.model:
        db.add(Retired(doc_id=doc.id, version=doc.version, model=doc.model))
    if doc.building:
        db.add(Retired(doc_id=doc.id, version=doc.version + 1, model=doc.building))


class Knowledge:
    def __init__(self, state):
        self.state = state
        self.model = 'local-char-1024-v1'
        self.embed = embed
        self.rerank = None
        self.pool = asyncio.Semaphore(2)

    def collection(self, model):
        vectors = self.state.vectors
        suffix = sha256(model.encode()).hexdigest()[:24]
        return vectors.client.get_or_create_collection(f'kb_{vectors.name}_{suffix}', embedding_function=None)

    async def recover(self):
        async with self.state.sessions.begin() as db:
            await db.execute(update(Document).where(Document.status == 'indexing').values(status='failed'))

    async def cleanup(self):
        async with self.state.sessions() as db:
            pending = list(await db.scalars(select(Retired).limit(100)))
        for item in pending:
            def remove():
                self.collection(item.model).delete(where={'$and': [{'doc': item.doc_id}, {'version': item.version}]})
            try:
                await asyncio.to_thread(remove)
            except Exception:
                continue  # 索引暂时不可用，保留待清理记录
            async with self.state.sessions.begin() as db:
                await db.delete(item)

    def write(self, owner, doc, row, model, encoder):
        version = doc.version + 1
        prefix = f'{owner}:{doc.kb_id}:{doc.id}:{version}:{model}'
        collection = self.collection(model)
        parts = read_segments(self.state.files, row)
        chunks = ((chunk, s.locator) for s in parts for chunk in split(s.text))
        for batch in batched(enumerate(chunks), 32):
            texts = [text for _, (text, _) in batch]
            vectors = encoder(texts)
            if len(vectors) != len(batch):
                raise ValueError('向量数量不匹配')
            collection.upsert(ids=[f'{prefix}:{i}' for i, _ in batch], embeddings=vectors, documents=texts,
                metadatas=[dict(owner=owner, kb=doc.kb_id, doc=doc.id, version=version, model=model,
                                locator=locator) for _, (_, locator) in batch])

    async def build(self, owner, doc, row):
        model, encoder = doc.building, self.embed
        async with self.pool:
            try:
                await asyncio.to_thread(self.write, owner, doc, row, model, encoder)
                success = True
            except Exception:
                success = False
        async with self.state.sessions.begin() as db:
            current = await db.get(Document, doc.id, with_for_update=True)
            if current is None:
                # 构建中删除：晚到的数据既不能激活，也要再次排入清理队列。
                db.add(Retired(doc_id=doc.id, version=doc.version + 1, model=model))
            elif success:
                current.building = None
                retire(db, current)
                current.version += 1
                current.model, current.status = model, 'ready'
            else:
                current.status = 'failed'
        await self.cleanup()
        return current
