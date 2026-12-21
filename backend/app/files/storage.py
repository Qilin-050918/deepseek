"""本地私有存储：永远不把用户文件名用作路径。"""
import asyncio
import re
from contextlib import contextmanager
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import FileResponse


def validate_key(key):
    if not re.fullmatch('[a-f0-9]{32}', key):
        raise ValueError('无效存储键')


class Storage:
    def __init__(self, root: Path):
        self.root = root

    @staticmethod
    def key() -> str:
        return uuid4().hex

    def path(self, key: str) -> Path:
        validate_key(key)
        return self.root / key

    @contextmanager
    def local_file(self, key):
        yield self.path(key)

    async def put(self, key: str, data: AsyncIterator[bytes]) -> None:
        target = self.path(key)
        target.parent.mkdir(exist_ok=True, parents=True)
        part = target.with_suffix('.part')
        try:
            with part.open('xb') as stream:
                async for block in data:
                    await asyncio.to_thread(stream.write, block)
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)

    async def open(self, key: str) -> AsyncIterator[bytes]:
        with self.path(key).open('rb') as stream:
            while block := await asyncio.to_thread(stream.read, 256 * 1024):
                yield block

    async def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


async def on_disk(store, key, action, *args):
    def work():
        with store.local_file(key) as path:
            return action(path, *args)
    return await asyncio.to_thread(work)


class PrivateFile(FileResponse):
    """保持 Range 支持；客户端断开后也要清理对象存储的临时副本。"""
    def __init__(self, store, key, **options):
        self.source = store.local_file(key)
        super().__init__(key, **options)

    async def __call__(self, scope, receive, send):
        try:
            self.path = await asyncio.to_thread(self.source.__enter__)
        except FileNotFoundError:
            raise HTTPException(404, '原件不可用') from None
        try:
            if not self.path.is_file():
                raise HTTPException(404, '原件不可用')
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.to_thread(self.source.__exit__, None, None, None)
