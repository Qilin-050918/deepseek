"""对外只发送已经提交的可见事件，模型等待期间不占数据库连接。"""
import asyncio
from contextlib import aclosing

from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.agents.budget import Budget
from app.agents.roles import Unavailable
from app.agents.supervisor import run_agent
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
from app.runs import compare
from app.runs.models import Candidate, Citation, Run, RunEvent
from app.runs.types import Event, RunInput


async def record(sessions, run_id: str, kind: str, data: dict, cid=None) -> Event:
    async with sessions.begin() as db:
        # 序号、正文、终态共用行锁。落败的一方返回已提交的终态，不再追加事件。
        run = await db.get(Run, run_id, with_for_update=True)
        if run.status != 'running':
            return Event.model_validate(await db.get(RunEvent, (run.id, run.seq)))
        if len(run.body['models']) == 2:
            return await compare.record(db, run, kind, data, cid)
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


async def stopped(state, run_id):
    # 仅接受已获授权的取消请求写入的信号；没有信号也要检查最终的 SQL 状态。
    if await state.cache.cancelled(run_id):
        return True
    async with state.sessions() as db:
        return await db.scalar(select(Run.status).where(Run.id == run_id)) != 'running'


async def watch_stop(state, run_id, stop):
    from sqlalchemy.exc import SQLAlchemyError
    while not stop.is_set():
        await asyncio.sleep(0.25)
        try:
            if await stopped(state, run_id):
                stop.set()
        except SQLAlchemyError:
            stop.set()  # 无法复核时不继续调用外部服务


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
        watcher = None
        if self.temporary is None and self.state.cache.client is not None:
            watcher = asyncio.create_task(watch_stop(self.state, self.run.id, self.stop))
        try:
            async for event in events(self.state, self.owner, self.run, self.stop, self.temporary):
                self.queue.put_nowait(event)
        finally:
            if watcher:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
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

    dual = len(body['models']) == 2

    async def save(kind, data, cid=None):
        if temporary is None:
            if cid:
                return await record(sessions, run.id, kind, data, cid)
            return await record(sessions, run.id, kind, data)
        if run.id not in temporary.runs:
            return Event(run_id=run.id, seq=run.seq + 1, type='run.cancelled', data={})
        return temporary.record(run.id, kind, data, cid)

    try:
        from app.media.images import drawing_request, generate_image
        image = body['output'] == 'image'
        offer = not dual and not image and drawing_request(body['text'])
        if image or offer:
            if temporary:
                mode = temporary.chat.mode
            else:
                async with sessions() as db:
                    mode = await db.scalar(select(Conversation.mode).where(Conversation.id == run.chat_id,
                                           Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None)))
                if mode is None:
                    raise MediaError('会话不可用')
            started = await save('run.started', {'chat_id':run.chat_id, 'effort':'auto'})
            yield started
            if started.type != 'run.started':
                return
            if mode == 'multi':
                from time import monotonic
                from app.agents.specialists.image import build
                before = monotonic()
                info = dict(node='specialist', role='image', task_id='image')
                step = await save('node.started', info)
                yield step
                if step.type != 'node.started':
                    return
                async def draw():
                    return await generate_image(state, scope, run, stop, temporary)
                graph = build(draw=draw if image else None)
                output = await graph.ainvoke({'instruction':body['text']})
                result = output.get('image')
                if stop.is_set():
                    yield await save('run.cancelled', {})
                    return
                step = await save('node.completed', dict(info, elapsed_ms=round((monotonic()-before)*1000),
                                                         tools_used=int(image), generations_used=0))
                yield step
                if step.type != 'node.completed':
                    return
            elif image:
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
        request = RunInput.model_validate(body)
        routes = compare.routes(request,state.catalog)
        route = routes[0]
        started = await save('run.started', {'chat_id': run.chat_id, 'effort': route.effort})
        yield started
        if started.type != 'run.started':
            return
        prefix = ''
        versions = []
        if temporary:
            if body.get('continue_id'):
                prefix = temporary.runs[body['continue_id']][1]['answer']
            chat, messages = temporary.chat, temporary.history.copy()
            saved = temporary.runs[run.id][1]
            ids = [c['id'] for c in saved['candidates']] if dual else [saved['candidate_id']]
        else:
            async with sessions() as db:
                if body.get('continue_id'):
                    from app.chat.actions import prefix as read_prefix
                    prefix = await read_prefix(db, run)
                messages = await path(db, scope, run.chat_id, body['parent_id'], versions)
                if body.get('regenerate_id'):
                    messages, versions = messages[:-2], versions[:-2]
                chat = await db.get(Conversation, run.chat_id)
                ids = [c.id for c,_ in await compare.rows(db,run)]
        provider = state.provider or SiliconFlow(state.settings.siliconflow_api_key, state.catalog)
        contexts = [TaskContext(scope, chat, run, cid, Budget(), stop, provider, choice, messages, state.search,
                                temporary=temporary is not None, sessions=None if temporary else sessions, version_ids=versions)
                    for cid,choice in zip(ids,routes,strict=True)]
        if not temporary and state.cache.client is not None:
            for side in contexts:
                side.check_stop = lambda: stopped(state, run.id)
        ctx = contexts[0]
        if chat.kb_id and (chat.mode == 'multi' or any(r.use_tools for r in routes)):
            from app.kb.retrieve import current, retrieve, valid_sources
            if await current(state.knowledge, ctx, chat.kb_id):
                for side in contexts:
                    side.retrieve = lambda query, side=side: retrieve(state.knowledge, side, query)
                    side.valid_sources = lambda docs=None, side=side: valid_sources(state.knowledge, side, docs)
        if not temporary and (chat.mode == 'multi' or any(r.use_tools for r in routes)):
            async with sessions() as db:
                enabled = await db.scalar(select(Memory.id).where(
                    Memory.user_id == scope.user_id, Memory.text.is_not(None)).limit(1))
            if enabled:
                async def read_memory(query, versions=None):
                    async with sessions() as db:
                        return await recall(db, state.vectors, scope, query, versions=versions, cache=state.cache)
                for side in contexts:
                    if chat.mode == 'multi':
                        side.recall = read_memory
                    else:
                        side.recall = lambda query, side=side: read_memory(query, side.memories)
        aliases = {r.alias for r in routes}
        if chat.mode == 'single':
            aliases.update(r.router_alias for r in routes)
        specs = [state.catalog.models[a] for a in aliases]
        window = min(m.context_window for m in specs)
        reserved = max(m.reserved_tokens for m in specs) + cost([{'role': 'user', 'content': body['text']}])
        continuation = []
        if prefix:
            continuation = [{'role':'user','content':body['text']}, {'role':'assistant','content':prefix}]
            request = request.model_copy(update={'text':'请从中断处接着写，不要重复已有内容。'})
            reserved += cost([continuation[1], {'role':'user','content':request.text}])
        if reserved > window:
            yield await save('run.failed', {'message': '当前问题超出模型窗口，请缩短后重试'})
            return
        from app.files.attachments import for_chat
        materials = await for_chat(ctx, state.files, temporary, window - reserved)
        if stop.is_set():
            yield await save('run.cancelled', {})
            return
        ctx.history = await build_context(ctx, window, reserved + cost(materials))
        if chat.mode == 'multi':
            for side in contexts:
                side.materials = materials
                side.attachments = ctx.attachments
                side.input_limit = window - max(m.reserved_tokens for m in specs)
        else:
            ctx.history = [*ctx.history, *materials]
        if dual:
            from copy import deepcopy
            contexts[1].history = deepcopy(ctx.history)
            successes = 0
            async with aclosing(chunks(compare.compare(contexts,request),stop)) as parts:
                async for cid,kind,data in parts:
                    if kind == 'candidate.started' and ctx.warning:
                        data['warning'] = ctx.warning
                    event = await save(kind,data,cid)
                    yield event
                    if event.type != kind:
                        return
                    successes += kind == 'candidate.completed'
            if stop.is_set():
                yield await save('run.cancelled', {})
            elif successes:
                yield await save('run.completed', {})
            else:
                yield await save('run.failed', {'message':'两路回答均失败，请检查模型后重试'})
            return
        if ctx.warning:
            warning = await save('context.warning', {'message': ctx.warning})
            yield warning
            if warning.type != 'context.warning':
                return
        if prefix:
            ctx.history.extend(continuation)
            first = await save('answer.delta', {'text':prefix})
            yield first
            if first.type != 'answer.delta':
                return
        added_text = False
        source = run_agent(ctx, request)
        async with aclosing(chunks(source, stop)) as parts:
            async for part in parts:
                if part.type == 'answer.delta' and part.data['text'].strip():
                    added_text = True
                event = await save(part.type, part.data)
                if event.type != part.type:
                    stop.set()
                    break
                yield event
        if prefix and not added_text and not stop.is_set():
            yield await save('run.failed', {'message':'没有收到新的续写正文，已保留原残片'})
            return
        yield await save('run.cancelled' if stop.is_set() else 'run.completed', {})
    except (MediaError, Unavailable) as exc:
        yield await save('run.failed', {'message': str(exc)})
    except Exception:
        # SDK 异常可能包含密钥、提示词或上游原始响应，不能原样写入事件。
        yield await save('run.failed', {'message': '生成失败或服务繁忙，请稍后重试'})
