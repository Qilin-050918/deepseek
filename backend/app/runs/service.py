from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.types import Scope
from app.chat import actions
from app.chat.models import Feedback, Conversation, Message, MessageVersion
from app.providers.catalog import Catalog
from app.runs import compare
from app.runs.models import Candidate, Run, RunEvent, new_id
from app.runs.types import Event, RunInput


async def owned_run(db: AsyncSession, scope: Scope, run_id: str) -> Run:
    run = await db.scalar(select(Run).join(Conversation).where(
        Run.id == run_id, Run.user_id == scope.user_id, Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None),
    ))
    if not run or run.status == 'removed':
        raise HTTPException(404, '运行不存在')
    return run


async def by_request(db: AsyncSession, scope: Scope, chat_id: str, request_id: str) -> Run:
    run = await db.scalar(select(Run).join(Conversation).where(
        Run.chat_id == chat_id, Run.request_id == request_id,
        Run.user_id == scope.user_id, Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None),
    ))
    if not run or run.status == 'removed':
        raise HTTPException(404, '运行不存在')
    return run


async def snapshot(db: AsyncSession, run: Run) -> dict:
    if len(run.body['models']) == 2:
        return await compare.snapshot(db, run)
    candidate = await db.scalar(select(Candidate).where(Candidate.run_id == run.id))
    answer = await db.get(MessageVersion, candidate.version_id)
    last = await db.get(RunEvent, (run.id, run.seq)) if run.seq else None
    usage = await db.scalar(select(RunEvent.data).where(RunEvent.run_id == run.id,
                            RunEvent.type == 'usage').order_by(RunEvent.seq.desc()).limit(1))
    trace = await db.scalars(select(RunEvent).where(
        RunEvent.run_id == run.id, RunEvent.candidate_id == candidate.id,
        RunEvent.type.in_(['node.started', 'node.completed', 'node.failed', 'tool.started',
                           'tool.completed', 'tool.failed', 'citation', 'context.warning', 'image', 'image.confirmation_needed']),
    ).order_by(RunEvent.seq))
    feedback = await db.get(Feedback, (run.user_id, answer.id))
    return {'feedback': actions.public(feedback), 'id': run.id, 'chat_id': run.chat_id, 'status': run.status, 'seq': run.seq,
            'trace': [Event.model_validate(event).model_dump() for event in trace],
            'effort': candidate.effort, 'usage': usage,
            'question_id': answer.parent_id,
            'input': run.body, 'answer': answer.text, 'candidate_id': candidate.id,
            'head_id': answer.id if run.status == 'completed' else run.body['parent_id'],
            'error': last.data.get('message') if last else None}


async def begin(db: AsyncSession, scope: Scope, chat_id: str, body: RunInput,
                catalog: Catalog) -> tuple[Run, bool]:
    # 结束鉴权查询的旧快照，拿到会话锁后再读取最新的请求和运行状态。
    await db.commit()
    chat = await db.scalar(select(Conversation).where(
        Conversation.id == chat_id, Conversation.user_id == scope.user_id, Conversation.deleted_at.is_(None),
    ).with_for_update())
    if not chat:
        raise HTTPException(404, '会话不存在')
    payload = body.model_dump(mode='json', exclude_unset=False)
    if body.output != 'image':
        payload.pop('image_confirmed')
        payload.pop('image_size')
    if not payload['vision_confirmed']:
        payload.pop('vision_confirmed')  # 保持旧请求重放兼容
    if not body.compare_confirmed:
        payload.pop('compare_confirmed')
    if not body.continue_id:
        payload.pop('continue_id')
    if not body.regenerate_id:
        payload.pop('regenerate_id', None)  # 兼容 0003 已有的幂等请求
    existing = await db.scalar(select(Run).where(Run.chat_id == chat_id, Run.user_id == scope.user_id,
                                                 Run.request_id == payload['request_id']))
    if existing:
        if existing.body != payload:
            raise HTTPException(409, '请求编号已用于其他内容')
        return existing, False
    active = await db.scalar(select(Run.id).where(Run.chat_id == chat_id, Run.status.in_(['running','choosing'])))
    if active:
        raise HTTPException(409, '当前会话已有回答正在生成或等待采用')
    choices = compare.routes(body, catalog)
    effort = choices[0].effort if choices else 'auto'
    if payload['parent_id'] != chat.head_id:
        raise HTTPException(409, '会话已更新，请刷新后重试')
    if 'kb_id' in body.model_fields_set:
        from app.kb.routes import check_ready
        await check_ready(db, scope, payload['kb_id'])
        chat.kb_id = payload['kb_id']
    prompt = None
    if body.regenerate_id:
        if str(body.regenerate_id) != chat.head_id:
            raise HTTPException(409, '请先选中要重答的版本')
        previous = await db.get(MessageVersion, chat.head_id)
        prompt = await db.get(MessageVersion, previous.parent_id)
        if not prompt or prompt.text != body.text:
            raise HTTPException(409, '重答不能修改原问题')
    from app.files.attachments import bind
    run, reply, _ = await add_turn(db, chat, payload, effort, prompt)
    if len(choices) == 2:
        other = Message(id=new_id(), chat_id=chat.id, run_id=run.id, role='assistant')
        db.add(other)
        await db.flush()
        version = MessageVersion(id=new_id(), message_id=other.id, parent_id=reply.parent_id, text='', status='running')
        db.add_all([version, Candidate(id=new_id(),run_id=run.id,alias=choices[1].alias,
                                       effort=choices[1].effort,version_id=version.id)])
    if body.continue_id:
        await actions.prefix(db, run)
    await bind(db, chat, reply.parent_id, payload['attachment_ids'], prompt is not None)
    await db.commit()
    return run, True


async def add_turn(db, chat, payload, effort, prompt=None):
    run = Run(chat_id=chat.id, user_id=chat.user_id, request_id=payload['request_id'], body=payload)
    db.add(run)
    await db.flush()
    if prompt is None:
        question = Message(id=new_id(), chat_id=chat.id, run_id=run.id, role='user')
        db.add(question)
        prompt = MessageVersion(id=new_id(), message_id=question.id, parent_id=chat.head_id,
                                text=payload['text'], status='completed')
        db.add(prompt)
    answer = Message(id=new_id(), chat_id=chat.id, run_id=run.id, role='assistant')
    db.add(answer)
    await db.flush()
    reply = MessageVersion(id=new_id(), message_id=answer.id, parent_id=prompt.id, text='', status='running')
    candidate = Candidate(id=new_id(), run_id=run.id, alias=payload['models'][0], effort=effort, version_id=reply.id)
    db.add_all([reply, candidate])
    await db.flush()
    return run, reply, candidate
