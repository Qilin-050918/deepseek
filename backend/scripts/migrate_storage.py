"""仅在停写的 Compose 演练库使用：先校验全部原件与派生文件，再一次性提交指针。"""
import argparse
import asyncio
from hashlib import sha256
import os
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# 独立进程不会加载应用路由，须先注册用户表，才能解析原件和作品的外键。
from app.auth import models as auth_models
from app.config import Settings
from app.files.jobs import Jobs, result_key
from app.files.models import Upload
from app.infra.objects import MinioStorage
from app.kb.index import Knowledge
from app.kb.models import Document, Library
from app.media.models import Artwork
from app.memory.models import Memory
from app.memory.vectors import Vectors
from scripts.stack_db import check_identity, check_url


async def checksum(storage, key):
    digest = sha256()
    length = 0
    async for block in storage.open(key):
        digest.update(block)
        length += len(block)
    return length, digest.hexdigest()


async def copy_verified(key, source, target, *, allow_copy=True):
    try:
        expected = await checksum(source, key)
    except FileNotFoundError:
        return False
    try:
        actual = await checksum(target, key)
    except FileNotFoundError:
        if not allow_copy:
            return False
        await target.put(key, source.open(key))
        actual = await checksum(target, key)
    return expected == actual


async def migrate_files(rows, source, target, *, destination='minio'):
    if destination not in ('local', 'minio'):
        raise ValueError('不支持的存储类型')
    changes = []
    for row in rows:
        if row.backend not in ('local', 'minio'):
            return False
        keys = [row.key]
        if isinstance(row, Upload):
            if row.status != 'ready':
                return False
            keys.append(result_key(row))
        for key in keys:
            # 回滚时绝不把新数据写回旧目录；缺少旧副本则停止切换。
            copying = destination == 'minio' and row.backend != destination
            if not await copy_verified(key, source, target, allow_copy=copying):
                return False
        if row.backend != destination:
            changes.append(row)
    for row in changes:
        row.backend = destination
    return True


async def rebuild(db, files, vectors):
    """在目标卷按已有有效版本重建，不激活未完成的构建或更改 MySQL 版本。"""
    index = Knowledge(SimpleNamespace(files=files, vectors=vectors))
    result = await db.execute(select(Document, Upload, Library.user_id)
        .join(Upload, Upload.id == Document.file_id).join(Library, Library.id == Document.kb_id)
        .where(Document.version > 0))
    total = 0
    for doc, row, owner in result:
        if owner != row.user_id or doc.model != index.model or row.status != 'ready':
            raise ValueError('文档归属、版本或模型不符合演练条件')
        previous = SimpleNamespace(id=doc.id, kb_id=doc.kb_id, version=doc.version - 1)
        await asyncio.to_thread(index.write, owner, previous, row, index.model, index.embed)
        total += 1
    for memory in await db.scalars(select(Memory).where(Memory.text.is_not(None))):
        await asyncio.to_thread(vectors.replace, memory.user_id, memory.id, memory.version, memory.text)
    return total


async def run(destination):
    settings = Settings(_env_file=None)
    url = os.environ['DATABASE_URL']
    check_url(url)
    engine = create_async_engine(url, hide_parameters=True)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False).begin() as db:
            await (await db.connection()).run_sync(check_identity)
            files = Jobs(SimpleNamespace(settings=settings), settings.storage_root)
            files.objects = MinioStorage.connect(settings)
            if not files.objects:
                raise ValueError('必须配置私有对象桶')
            await asyncio.to_thread(files.objects.prepare)
            rows = list(await db.scalars(select(Upload).where(Upload.status != 'cancelled').with_for_update()))
            rows.extend(await db.scalars(select(Artwork).with_for_update()))
            src, dst = files.store, files.objects
            if destination == 'local':
                src, dst = dst, src
            changes = sum(row.backend != destination for row in rows)
            if not await migrate_files(rows, src, dst, destination=destination):
                raise ValueError('存在不完整原件、未完成任务或校验差异；不切换指针')
            count = await rebuild(db, files, Vectors(settings.chroma_root))
        print(f'校验完成：记录 {len(rows)}，切换 {changes} 至 {destination}，重建文档 {count}')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--to', required=True, choices=('local', 'minio'))
    parser.add_argument('--offline-backup-verified', action='store_true', required=True,
                        help='确认已停写且已验证备份可恢复')
    asyncio.run(run(parser.parse_args().to))
