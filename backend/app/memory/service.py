"""数据库先撤销版本，再同步索引。索引仅给出候选 ID，永远不是原文来源。"""
import asyncio

from fastapi import HTTPException
from sqlalchemy import select

from app.memory.models import Memory


async def sync_one(db, vectors, owner, key):
    row = await db.scalar(select(Memory).where(Memory.id == key, Memory.user_id == owner)
                          .with_for_update().execution_options(populate_existing=True))
    if row is None or not row.pending:
        await db.commit()
        return True
    try:
        await asyncio.to_thread(vectors.replace, owner, key, row.version, row.text)
    except Exception:
        # 已提交的 pending 标记用于下次补偿，不回滚删除或修改。
        await db.rollback()
        return False
    if row.text is None:
        await db.delete(row)
    else:
        row.pending = False
    await db.commit()
    return True


async def change(db, vectors, scope, text, key=None):
    if key is None:
        row = Memory(user_id=scope.user_id, text=text)
        db.add(row)
    else:
        row = await db.scalar(select(Memory).where(Memory.id == key, Memory.user_id == scope.user_id,
                                                    Memory.text.is_not(None)).with_for_update())
        if not row:
            raise HTTPException(404, '记忆不存在')
        row.text, row.pending = text, True
        row.version += 1
    await db.commit()
    key = row.id
    done = await sync_one(db, vectors, scope.user_id, key)
    return {'id': key, 'pending': not done}


async def recall(db, vectors, scope, query: str, *, versions=None, cache=None) -> list[str]:
    try:
        if cache is not None and cache.client is not None:
            revision = await db.execute(select(Memory.id, Memory.version, Memory.pending).where(
                Memory.user_id == scope.user_id, Memory.text.is_not(None)))
            hits = await cache.candidates(vectors, scope.user_id, query, [tuple(r) for r in revision])
        else:
            hits = await asyncio.to_thread(vectors.query, scope.user_id, query)
    except Exception:
        return []
    if not hits:
        return []
    # 读取最新提交版本，不重用鉴权时的 MySQL 一致性快照。
    await db.commit()
    rows = await db.scalars(select(Memory).where(Memory.user_id == scope.user_id,
                            Memory.id.in_([key for key, _ in hits]), Memory.text.is_not(None))
                            .execution_options(populate_existing=True))
    valid = {(row.id, row.version): row.text for row in rows}
    if versions is not None:
        versions.update(hit for hit in hits if hit in valid)
    return [valid[hit] for hit in hits if hit in valid]


async def still_current(sessions, scope, versions):
    # 只查权威库，不依赖可能仍在等待清理的向量副本。
    async with sessions() as db:
        rows = await db.execute(select(Memory.id, Memory.version).where(
            Memory.user_id == scope.user_id, Memory.text.is_not(None),
            Memory.id.in_([key for key, _ in versions])))
        return versions <= {(key, version) for key, version in rows}
