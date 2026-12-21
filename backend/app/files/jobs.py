"""开发期单进程工作池。数据库状态决定可见性，取消后晚到的结果不得发布。"""
import asyncio
from datetime import timedelta
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select, update

from app.files.models import Upload
from app.files.storage import Storage


def result_key(row):
    return uuid5(UUID(row.key), 'segments').hex


class Jobs:
    def __init__(self, state, root):
        self.state = state
        self.store = Storage(root / 'private')
        self.transient = Storage(root / 'temporary')
        self.pool = asyncio.Semaphore(2)
        self.tasks = {}
        self.local = {}
        self.pending_paths = set()

    def storage(self, row):
        return self.transient if row.backend == 'temporary' else self.store

    async def recover(self):
        async with self.state.sessions.begin() as db:
            await db.execute(update(Upload).where(Upload.status.in_(['queued', 'running'])).values(
                status='failed', error='处理被中断，请重试'))
        for root in (self.store.root, self.transient.root):
            for path in root.glob('*'):
                if path.is_file() and (root == self.transient.root or path.suffix == '.part'):
                    self.unlink(path)
        await self.retry_removals()

    def unlink(self, path):
        try:
            path.unlink(missing_ok=True)
            self.pending_paths.discard(path)
        except OSError:
            # Windows 下载流可能仍占用该文件；不影响撤销会话或文件权限。
            self.pending_paths.add(path)

    async def retry_removals(self):
        for path in list(self.pending_paths):
            self.unlink(path)
        async with self.state.sessions.begin() as db:
            rows = await db.scalars(select(Upload).where(Upload.status == 'deleting').with_for_update())
            for row in rows:
                await self.remove(row)
                if all(self.store.path(k) not in self.pending_paths for k in (row.key, result_key(row))):
                    await db.delete(row)

    def close_chat(self, chat_id):
        for key, row in list(self.local.items()):
            if row.chat_id == chat_id:
                self.local.pop(key)
                row.status = 'cancelled'
                for part in (row.key, result_key(row)):
                    self.unlink(self.transient.path(part))

    async def remove(self, row):
        for part in (row.key, result_key(row)):
            self.unlink(self.storage(row).path(part))

    async def expire(self, now):
        async with self.state.sessions.begin() as db:
            rows = list(await db.scalars(select(Upload).where(Upload.status != 'deleting',
                Upload.created_at <= now - timedelta(hours=24), ~Upload.bound).with_for_update()))
            for row in rows:
                row.status = 'deleting'
        await self.retry_removals()
        return [row.id for row in rows]

    async def get(self, db, scope, file_id, *, lock=False):
        row = self.local.get(file_id)
        if row:
            if self.state.temporary.get(scope, row.chat_id) is None:
                raise HTTPException(404, '文件不存在')
        else:
            row = await db.get(Upload, file_id, with_for_update=lock)
        if not row or row.user_id != scope.user_id or row.status == 'deleting':
            raise HTTPException(404, '文件不存在')
        if row.bound:
            from app.chat.models import Conversation
            from app.files.attachments import refs
            from app.files.models import Attachment
            visible = await db.scalar(refs().where(Attachment.file_id == row.id,
                Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None)))
            if not visible:
                from app.kb.models import Document, Library
                visible = await db.scalar(select(Document.id).join(Library).where(
                    Document.file_id == row.id, Library.user_id == scope.user_id))
            if not visible:
                raise HTTPException(404, '文件不存在')
        return row

    def enqueue(self, row):
        task = asyncio.create_task(self.process(row))
        self.tasks[row.id] = task
        task.add_done_callback(lambda done: self.tasks.pop(row.id, None) if self.tasks.get(row.id) is done else None)

    async def transition(self, row, expected, status, error=None):
        if row.backend == 'temporary':
            if row.id not in self.local or row.status != expected:
                return False
            row.status, row.error = status, error
            return True
        async with self.state.sessions.begin() as db:
            changed = await db.execute(update(Upload).where(Upload.id == row.id, Upload.status == expected)
                                       .values(status=status, error=error))
            return changed.rowcount == 1

    def parse(self, path, name):
        import json
        from app.files.archive import Expansion
        from app.files.extract import extract
        from app.files.limits import kind
        if kind(name) in ('image', 'audio', 'video'):
            return b''  # 本阶段只提供媒体验证、存储和下载
        settings = self.state.settings
        limits = Expansion(settings.archive_count, settings.archive_bytes)
        parts = extract(path.read_bytes(), name, limits)
        return json.dumps([(p.text, p.locator) for p in parts], ensure_ascii=False).encode()

    async def process(self, row):
        async with self.pool:
            if not await self.transition(row, 'queued', 'running'):
                return
            store = self.storage(row)
            try:
                result = await asyncio.to_thread(self.parse, store.path(row.key), row.name)
                if result:
                    async def blocks():
                        yield result
                    await store.put(result_key(row), blocks())
                if not await self.transition(row, 'running', 'ready'):
                    await store.delete(result_key(row))
            except Exception:
                await store.delete(result_key(row))
                await self.transition(row, 'running', 'failed', '解析失败，请检查格式、内容和解压限制后重试')
