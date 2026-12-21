"""对外只发送已经提交的可见事件，模型等待期间不占数据库连接。"""
import asyncio
from contextlib import aclosing

from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.agents.budget import Budget
from app.agents.single import run_single
from app.agents.state import TaskContext
from app.auth.types import Scope
from app.chat.catalog import title_for
from app.chat.history import path
from app.chat.models import Conversation, MessageVersion
from app.media.work import MediaError
from app.memory.context import build_context, cost
from app.memory.models import Memory
from app.memory.service import recall
from app.providers.siliconflow import SiliconFlow
from app.runs.models import Candidate, Citation, Run, RunEvent
from app.runs.types import Event, RunInput


async def record(sessions, run_id: str, kind: str, data: dict) -> Event:
    async with sessions.begin() as db:
        # 序号、正文、终态共用行锁。落败的一方返回已提交的终态，不再追加事件。
        run = await db.get(Run, run_id, with_for_update=True)
        if run.status != 'running':
            return Event.model_validate(await db.get(RunEvent, (run.id, run.seq)))
        candidate = await db.scalar(select(Candidate).where(Candidate.run_id == run_id))
        answer = await db.get(MessageVersion, candidate.version_id)
        if kind == 'run.completed' and not answer.text.strip():
            kind, data = 'run.failed', {'message': '模型没有返回有效正文，请重试'}
        if kind == 'answer.delta':
            answer.text += data['text']
        elif kind == 'citation':
            db.add(Citation(candidate_id=candidate.id, source=data))
        elif kind in ('run.completed', 'run.cancelled', 'run.failed'):
            run.status = answer.status = data.get('status', kind.split('.')[1])
            if kind == 'run.completed':
                chat = await db.get(Conversation, run.chat_id)
                if not chat.title:
                    chat.title = title_for(run.body['text'])
                chat.head_id = answer.id
                data = {'head_id': answer.id, 'question_id': answer.parent_id}
        run.seq += 1
        event = RunEvent(run_id=run.id, seq=run.seq, type=kind, data=data,
                         candidate_id=None if kind.startswith('run.') else candidate.id)
        db.add(event)
        return Event.model_validate(event)


async def chunks(source, stop: asyncio.Event):
    """上游暂停时也能及时退出；取消的是读取任务，而不是写数据库的事务。"""
    stopped = asyncio.create_task(stop.wait())
    try:
        async with aclosing(source):
            while not stop.is_set():
                next_part = asyncio.create_task(anext(source, None))
                try:
                    await asyncio.wait([stopped, next_part], return_when=asyncio.FIRST_COMPLETED)
                finally:
                    if not next_part.done():
                        next_part.cancel()
                        await asyncio.gather(next_part, return_exceptions=True)
                if stop.is_set():
                    break
                part = next_part.result()
                if part is None:
                    break
                yield part
    finally:
        stopped.cancel()
        await asyncio.gather(stopped, return_exceptions=True)


async def recover(sessions):
    async with sessions() as db:
        ids = list(await db.scalars(select(Run.id).where(Run.status == 'running')))
    for run_id in ids:
        await record(sessions, run_id, 'run.failed', {'status': 'interrupted', 'message': '服务重启，生成已中断，请手动重试'})


class RunResponse(StreamingResponse):
    """将 ASGI 断线与数据库事务隔离，结束响应前等待生产者落盘。"""
    def __init__(self, state, scope: Scope, run: Run, temporary=None):
        self.temporary = temporary
        self.state, self.owner, self.run = state, scope, run
        self.queue = asyncio.Queue()
        self.stop = state.stops[run.id] = asyncio.Event()
        super().__init__(self.frames(), media_type='text/event-stream',
                         headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    async def frames(self):
        while (event := await self.queue.get()) is not None:
            yield f'data: {event.model_dump_json()}\n\n'

    async def produce(self):
        try:
            async for event in events(self.state, self.owner, self.run, self.stop, self.temporary):
                self.queue.put_nowait(event)
        finally:
            self.state.stops.pop(self.run.id, None)
            self.queue.put_nowait(None)

    async def __call__(self, scope, receive, send):
        producer = asyncio.create_task(self.produce())
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.stop.set()
            await asyncio.shield(producer)


async def events(state, scope: Scope, run: Run, stop: asyncio.Event, temporary=None):
    sessions = state.sessions
    body = run.body

    async def save(kind, data):
        if temporary is None:
            return await record(sessions, run.id, kind, data)
        if run.id not in temporary.runs:
            return Event(run_id=run.id, seq=run.seq + 1, type='run.cancelled', data={})
        return temporary.record(run.id, kind, data)

    try:
        from app.media.images import drawing_request, generate_image
        image = body['output'] == 'image'
        offer = not image and drawing_request(body['text'])
        if image or offer:
            started = await save('run.started', {'chat_id':run.chat_id, 'effort':'auto'})
            yield started
            if started.type != 'run.started':
                return
            if image:
                result = await generate_image(state, scope, run, stop, temporary)
            if image:
                if not result or stop.is_set():
                    yield await save('run.cancelled', {})
                    return
                event = await save('image', result)
                answer = '已模拟生成一张图片，未调用真实绘图服务。' if result['simulated'] else '已生成一张图片。'
            else:
                event = await save('image.confirmation_needed', {})
                answer = '尚未生成图片，请先检查提示词并确认绘图。'
            yield event
            if event.type.startswith('run.'):
                return
            delta = await save('answer.delta', {'text':answer})
            yield delta
            if delta.type == 'answer.delta':
                yield await save('run.cancelled' if stop.is_set() else 'run.completed', {})
            return
        route = state.catalog.for_chat(body['models'][0], body['effort'], text=body['text'])
        started = await save('run.started', {'chat_id': run.chat_id, 'effort': route.effort})
        yield started
        if started.type != 'run.started':
            return
        versions = []
        if temporary:
            chat, messages = temporary.chat, temporary.history.copy()
            candidate_id = temporary.runs[run.id][1]['candidate_id']
        else:
            async with sessions() as db:
                messages = await path(db, scope, run.chat_id, body['parent_id'], versions)
                if body.get('regenerate_id'):
                    messages, versions = messages[:-2], versions[:-2]
                chat = await db.get(Conversation, run.chat_id)
                candidate_id = await db.scalar(select(Candidate.id).where(Candidate.run_id == run.id))
        provider = state.provider or SiliconFlow(state.settings.siliconflow_api_key, state.catalog)
        ctx = TaskContext(scope, chat, run, candidate_id, Budget(), stop, provider, route, messages, state.search,
                          temporary=temporary is not None, sessions=None if temporary else sessions, version_ids=versions)
        if chat.kb_id and route.use_tools:
            from app.kb.retrieve import current, retrieve, valid_sources
            if await current(state.knowledge, ctx, chat.kb_id):
                ctx.retrieve = lambda query: retrieve(state.knowledge, ctx, query)
                ctx.valid_sources = lambda: valid_sources(state.knowledge, ctx)
        if not temporary and route.use_tools:
            async with sessions() as db:
                enabled = await db.scalar(select(Memory.id).where(
                    Memory.user_id == scope.user_id, Memory.text.is_not(None)).limit(1))
            if enabled:
                async def read_memory(query):
                    async with sessions() as db:
                        return await recall(db, state.vectors, scope, query)
                ctx.recall = read_memory
        specs = [state.catalog.models[a] for a in {route.alias, route.router_alias}]
        window = min(m.context_window for m in specs)
        reserved = max(m.reserved_tokens for m in specs) + cost([{'role': 'user', 'content': body['text']}])
        if reserved > window:
            yield await save('run.failed', {'message': '当前问题超出模型窗口，请缩短后重试'})
            return
        from app.files.attachments import for_chat
        materials = await for_chat(ctx, state.files, temporary, window - reserved)
        if stop.is_set():
            yield await save('run.cancelled', {})
            return
        ctx.history = await build_context(ctx, window, reserved + cost(materials))
        ctx.history = [*ctx.history, *materials]
        if ctx.warning:
            warning = await save('context.warning', {'message': ctx.warning})
            yield warning
            if warning.type != 'context.warning':
                return
        source = run_single(ctx, RunInput.model_validate(body))
        async with aclosing(chunks(source, stop)) as parts:
            async for part in parts:
                event = await save(part.type, part.data)
                if event.type != part.type:
                    stop.set()
                    break
                yield event
        yield await save('run.cancelled' if stop.is_set() else 'run.completed', {})
    except MediaError as exc:
        yield await save('run.failed', {'message': str(exc)})
    except Exception:
        # SDK 异常可能包含密钥、提示词或上游原始响应，不能原样写入事件。
        yield await save('run.failed', {'message': '生成失败或服务繁忙，请稍后重试'})
