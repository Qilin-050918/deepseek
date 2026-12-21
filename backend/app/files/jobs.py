"""开发期单进程工作池。数据库状态决定可见性，取消后晚到的结果不得发布。"""
import asyncio
from datetime import timedelta
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select, update

from app.files.models import Upload
from app.media.work import Work, MediaError
from app.files.storage import Storage, on_disk
from app.infra.objects import StorageError


def result_key(row):
    return uuid5(UUID(row.key), 'segments').hex


class Jobs:
    def __init__(self, state, root):
        self.state = state
        self.objects = None
        self.store = Storage(root / 'private')
        self.transient = Storage(root / 'temporary')
        self.pool = asyncio.Semaphore(2)
        self.tasks = {}
        self.workers = {}
        self.closing = False
        self.local = {}
        self.artworks = {}
        self.pending_paths = set()

    def storage(self, row):
        if row.backend == 'temporary':
            return self.transient
        if row.backend == 'local':
            return self.store
        if row.backend == 'minio' and self.objects is not None:
            return self.objects
        raise StorageError('文件所在的存储服务未配置')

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
                try:
                    await self.remove(row)
                except StorageError:
                    continue  # 保留 deleting 行，恢复后幂等重试
                if row.backend != 'local' or all(self.store.path(k) not in self.pending_paths for k in (row.key, result_key(row))):
                    await db.delete(row)

    def close_chat(self, chat_id):
        for image_id, (owner_chat, row) in list(self.artworks.items()):
            if owner_chat == chat_id:
                self.artworks.pop(image_id)
                self.unlink(self.transient.path(row.key))
        for key, row in list(self.local.items()):
            if row.chat_id == chat_id:
                self.local.pop(key)
                if worker := self.workers.get(key):
                    worker.cancel()
                row.status = 'cancelled'
                for part in (row.key, result_key(row)):
                    self.unlink(self.transient.path(part))

    async def discard(self, store, key):
        if isinstance(store, Storage):
            self.unlink(store.path(key))
        else:
            await store.delete(key)

    async def remove(self, row):
        for part in (row.key, result_key(row)):
            await self.discard(self.storage(row), part)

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

    def enqueue(self, row, frame_model=None):
        task = asyncio.create_task(self.process(row, frame_model))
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

    def parse(self, path, name, work):
        import json
        from app.files.archive import Expansion
        from app.files.extract import extract
        from app.files.limits import kind
        from app.media.vision import image_parts
        settings = self.state.settings
        if kind(name) == 'image':
            parts = image_parts(path.read_bytes(), work)
        elif kind(name) in ('audio', 'video'):
            from app.media.video import analyse_video
            parts = analyse_video(path, work)
        else:
            limits = Expansion(settings.archive_count, settings.archive_bytes)
            parts = extract(path.read_bytes(), name, limits, work)
        return json.dumps([(p.text, p.locator) for p in parts], ensure_ascii=False).encode()

    async def process(self, row, frame_model=None):
        async with self.pool:
            if self.closing:
                await self.transition(row, 'queued', 'failed', '服务中断，请重试')
                return
            work = self.workers[row.id] = Work(self.state.settings)
            work.frame_model = frame_model
            store = None
            try:
                store = self.storage(row)
                if not await self.transition(row, 'queued', 'running'):
                    return
                result = await on_disk(store, row.key, self.parse, row.name, work)
                if not result or work.cancelled.is_set():
                    raise MediaError('处理已中断，请重试')
                if work.frames:
                    from app.media.video import describe_frames
                    result = await describe_frames(self.state.vision, work, result)

                async def blocks():
                    yield result
                await store.put(result_key(row), blocks())
                if work.cancelled.is_set():
                    raise MediaError('处理已中断，请重试')
                if not await self.transition(row, 'running', 'ready'):
                    await self.discard(store, result_key(row))
            except Exception as exc:
                if store is not None:
                    try:
                        await self.discard(store, result_key(row))
                    except StorageError:
                        pass
                message = str(exc) if isinstance(exc, MediaError) else '解析失败，请检查格式、内容和解压限制后重试'
                await self.transition(row, 'running', 'failed', message)
            finally:
                if self.workers.get(row.id) is work:
                    self.workers.pop(row.id)
