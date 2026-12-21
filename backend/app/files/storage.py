"""本地私有存储：永远不把用户文件名用作路径。"""
import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4


class Storage:
    def __init__(self, root: Path):
        self.root = root

    @staticmethod
    def key() -> str:
        return uuid4().hex

    def path(self, key: str) -> Path:
        if not re.fullmatch('[a-f0-9]{32}', key):
            raise ValueError('无效存储键')
        return self.root / key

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
