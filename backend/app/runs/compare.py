"""两个只读候选独立运行，持久化和编号由唯一消费者完成。"""
import asyncio
from contextlib import aclosing
from time import monotonic

from fastapi import HTTPException
from sqlalchemy import select

from app.agents.supervisor import run_agent
from app.chat.models import Conversation, MessageVersion, Feedback
from app.chat.actions import public
from app.runs.models import Candidate, Citation, Run, RunEvent, new_id
from app.runs.types import Event


def routes(body, catalog):
    if body.output == 'image':
        return []
    try:
        choices = [catalog.for_chat(alias, body.effort, text=body.text) for alias in body.models]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if len(choices) == 2 and choices[0].answer == choices[1].answer:
        raise HTTPException(422, '请选择两个不同的模型')
    return choices


async def compare(contexts, body):
    queue = asyncio.Queue()

    async def execute(ctx):
        start = monotonic()
        success = False
        try:
            async with aclosing(run_agent(ctx, body)) as source:
                async for event in source:
                    if event.type == 'answer.delta' and event.data['text'].strip():
                        success = True
                    queue.put_nowait((ctx.candidate_id, event.type, event.data))
        except Exception:
            success = False
        finally:
            kind = 'candidate.completed' if success else 'candidate.failed'
            queue.put_nowait((ctx.candidate_id, kind, {'elapsed_ms':round((monotonic()-start)*1000)}))

    for ctx in contexts:
        yield ctx.candidate_id, 'candidate.started', {'alias':ctx.route.alias, 'effort':ctx.route.effort}
    tasks = [asyncio.create_task(execute(ctx)) for ctx in contexts]
    remaining = len(tasks)
    try:
        while remaining:
            cid, kind, data = await queue.get()
            if kind in ('candidate.completed', 'candidate.failed'):
                remaining -= 1
            yield cid, kind, data
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def new_side(cid, alias, effort):
    return dict(id=cid, alias=alias, effort=effort, answer='', status='running', usage=None, elapsed_ms=None, trace=[])


def update(side, event):
    kind, data = event.type, event.data
    if kind == 'answer.delta':
        side['answer'] += data['text']
    elif kind == 'usage':
        side['usage'] = data
    elif kind in ('candidate.completed','candidate.failed'):
        side.update(status=kind.split('.')[1], elapsed_ms=data['elapsed_ms'])
    elif kind == 'candidate.started' and data.get('warning'):
        side['trace'].append({**event.model_dump(), 'type':'context.warning','data':{'message':data['warning']}})
    elif kind.startswith(('node.', 'tool.')) or kind in ('citation','context.warning'):
        side['trace'].append(event.model_dump())


async def rows(db, run):
    result = await db.execute(select(Candidate, MessageVersion).join(MessageVersion,
        Candidate.version_id == MessageVersion.id).where(Candidate.run_id == run.id))
    return sorted(result.all(), key=lambda row: run.body['models'].index(row[0].alias))


async def record(db, run, kind, data, cid):
    pairs = await rows(db, run)
    if cid:
        version = next(v for c,v in pairs if c.id == cid)
        if kind == 'answer.delta':
            version.text += data['text']
        elif kind == 'citation':
            db.add(Citation(candidate_id=cid, source=data))
        elif kind in ('candidate.completed', 'candidate.failed'):
            version.status = 'ready' if kind == 'candidate.completed' else 'failed'
    if kind in ('run.cancelled','run.failed','run.completed'):
        unfinished = data.get('status',kind.split('.')[1])
        if any(v.status == 'ready' for _,v in pairs):
            kind = 'run.completed'
        run.status = 'choosing' if kind == 'run.completed' else unfinished
        for _,version in pairs:
            if version.status == 'running':
                version.status = unfinished
        if kind == 'run.completed':
            data = {'head_id':run.body['parent_id'], 'question_id':pairs[0][1].parent_id,
                    'unfinished':unfinished}
            chat = await db.get(Conversation, run.chat_id)
            from app.chat.catalog import title_for
            chat.title = chat.title or title_for(run.body['text'])
    run.seq += 1
    event = RunEvent(run_id=run.id, candidate_id=cid, seq=run.seq, type=kind, data=data)
    db.add(event)
    return Event.model_validate(event)


async def snapshot(db, run):
    pairs = await rows(db, run)
    sides = {c.id:new_side(c.id,c.alias,c.effort) for c,v in pairs}
    selected = None
    for c,v in pairs:
        sides[c.id].update(answer=v.text, status='completed' if v.status == 'ready' else v.status)
        if v.status == 'completed':
            selected = sides[c.id]
    events = await db.scalars(select(RunEvent).where(RunEvent.run_id == run.id,
        RunEvent.type != 'answer.delta').order_by(RunEvent.seq))
    error = None
    for event in events:
        if event.candidate_id:
            update(sides[event.candidate_id], Event.model_validate(event))
        elif event.type == 'run.failed':
            error = event.data.get('message')
    head = next((v.id for _,v in pairs if v.status == 'completed'),run.body['parent_id'])
    saved = dict(id=run.id, chat_id=run.chat_id, input=run.body, seq=run.seq, error=error,
                 status='completed' if run.status == 'choosing' else run.status,
                 candidates=list(sides.values()), candidate_id=pairs[0][0].id, question_id=pairs[0][1].parent_id,
                 head_id=head, answer='', trace=[], effort=run.body['effort'], usage=None)
    if selected:
        choose(saved,selected,head)
        saved['feedback'] = public(await db.get(Feedback, (run.user_id, head)))
    return saved


def choose(saved, side, head):
    saved.update(candidate_id=side['id'], adopted_id=side['id'], head_id=head,
                 answer=side['answer'], effort=side['effort'], usage=side['usage'], trace=side['trace'])


async def adopt(db, scope, run, cid):
    chat_id = run.chat_id
    await db.commit()
    chat = await db.scalar(select(Conversation).where(Conversation.id == chat_id,
        Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None)).with_for_update())
    if not chat:
        raise HTTPException(404,'会话不存在')
    await db.refresh(run,with_for_update=True)
    if len(run.body.get('models',[])) != 2:
        raise HTTPException(404,'对比不存在')
    version = next((v for c,v in await rows(db,run) if c.id == cid), None)
    if not version:
        raise HTTPException(404,'候选不存在')
    if run.status == 'completed' and version.status == 'completed':
        return await snapshot(db,run)
    if run.status != 'choosing' or version.status != 'ready' or chat.head_id != run.body['parent_id']:
        raise HTTPException(409,'只能采用本轮已结算的成功候选')
    chat.head_id = version.id
    version.status = run.status = 'completed'
    await db.flush()
    result = await snapshot(db,run)
    await db.commit()
    return result


def adopt_temporary(item, run_id, cid):
    run, saved = item.runs[run_id]
    if saved.get('adopted_id') == cid:
        return
    side = next((c for c in saved.get('candidates',[]) if c['id']==cid),None)
    if not side:
        raise HTTPException(404,'候选不存在')
    if run.status != 'choosing' or side['status'] != 'completed':
        raise HTTPException(409,'候选不可采用')
    run.status = 'completed'
    item.chat.head_id = new_id()
    choose(saved, side, item.chat.head_id)
    item.history.extend([{'role':'user','content':run.body['text']}, {'role':'assistant','content':side['answer']}])
