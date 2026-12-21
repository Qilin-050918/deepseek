"""消息版本按共同问题分组。分支重建 ID；删除只处理已预览的路径。"""
from fastapi import HTTPException
from sqlalchemy import delete, select, update

from app.memory.models import Summary

from app.chat.models import Conversation, Message, MessageVersion
from app.chat.types import Chat
from app.runs.models import Candidate, Citation, Run, RunEvent, new_id
from app.runs.service import add_turn, snapshot


async def owned(db, scope, chat_id, *, lock=False, trashed=False):
    query = select(Conversation).where(Conversation.id == chat_id, Conversation.user_id == scope.user_id)
    if lock:
        await db.commit()  # 放弃身份查询产生的旧快照
        query = query.with_for_update()
    chat = await db.scalar(query)
    if not chat or (chat.deleted_at is not None) != trashed:
        raise HTTPException(404, '会话不存在')
    if lock and await db.scalar(select(Run.id).where(Run.chat_id == chat.id, Run.status == 'running')):
        raise HTTPException(409, '请先停止当前生成')
    return chat


async def tree(db, chat):
    rows = await db.execute(select(MessageVersion, Message).join(Message, Message.id == MessageVersion.message_id)
                            .join(Run, Run.id == Message.run_id)
                            .where(Message.chat_id == chat.id, MessageVersion.status == 'completed', Run.status == 'completed')
                            .order_by(Run.created_at, Run.id))
    return {v.id: (v, m) for v, m in rows}


def continuation(nodes, version_id):
    # 只能向下跟随这一版的完整后继；同一问题的其他回答不属于它的子树。
    child = {v.parent_id: key for key, (v, _) in nodes.items()}
    seen = set()
    while version_id in child:
        if version_id in seen:
            raise HTTPException(409, '消息版本异常')
        seen.add(version_id)
        version_id = child[version_id]
    return version_id


def chain(nodes, head):
    result, seen = [], set()
    while head:
        if head not in nodes or head in seen:
            raise HTTPException(409, '消息版本不可用')
        seen.add(head)
        result.append(head)
        head = nodes[head][0].parent_id
    return result[::-1]


async def history(db, scope, chat_id):
    chat = await owned(db, scope, chat_id)
    nodes = await tree(db, chat)
    turns = []
    versions = {}
    for version, message in nodes.values():
        if message.role == 'assistant':
            versions.setdefault(version.parent_id, []).append(version.id)
    for key in chain(nodes, chat.head_id)[1::2]:
        answer, message = nodes[key]
        run = await db.get(Run, message.run_id)
        item = await snapshot(db, run)
        item.update(question_id=answer.parent_id, versions=sorted(versions[answer.parent_id]))
        turns.append(item)
    pending = await db.scalar(select(Run).where(Run.chat_id == chat.id, Run.status == 'choosing'))
    if pending:
        turns.append(await snapshot(db,pending))
    return {'id': chat.id, 'mode': chat.mode, 'head_id': chat.head_id, 'turns': turns, 'model_alias': chat.model_alias, 'effort': chat.effort, 'kb_id': chat.kb_id}


async def fork(db, scope, chat_id, data, jobs):
    original = await owned(db, scope, chat_id, lock=True)
    nodes = await tree(db, original)
    path = chain(nodes, original.head_id)
    at = str(data.at_id)
    if at not in path or nodes[at][1].role != ('user' if data.edit else 'assistant'):
        raise HTTPException(404, '分支起点不可用')
    path = path[:path.index(at) + (0 if data.edit else 1)]
    copy = Conversation(user_id=scope.user_id, mode=data.mode, forked_from=original.id,
                        title=('分支 · ' + (original.title or '新对话'))[:160], model_alias=original.model_alias, effort=original.effort)
    db.add(copy)
    await db.flush()
    for index in range(0, len(path), 2):
        question = nodes[path[index]][0]
        answer, message = nodes[path[index + 1]]
        source = await snapshot(db, await db.get(Run, message.run_id))
        payload = dict(source['input'], request_id=new_id(), parent_id=copy.head_id, text=question.text)
        payload.pop('regenerate_id', None)
        payload.pop('continue_id', None)
        if source.get('adopted_id'):
            payload['models'] = [next(c['alias'] for c in source['candidates'] if c['id']==source['adopted_id'])]
            payload.pop('compare_confirmed', None)
        from app.files.models import Attachment
        keys = list(await db.scalars(select(Attachment.file_id).where(Attachment.version_id == question.id)))
        payload['attachment_ids'] = keys
        run, reply, candidate = await add_turn(db, copy, payload, source['effort'])
        db.add_all(Attachment(file_id=key, version_id=reply.parent_id) for key in keys)
        run.status = reply.status = 'completed'
        reply.text, copy.head_id = answer.text, reply.id
        # 复制可见出处，不复制模型状态、后继轮次或原会话执行过程。
        for event in source['trace']:
            if event['type'] in ('citation', 'image', 'image.confirmation_needed'):
                run.seq += 1
                if event['type'] == 'citation':
                    db.add(Citation(candidate_id=candidate.id, source=event['data']))
                db.add(RunEvent(run_id=run.id, candidate_id=candidate.id, seq=run.seq,
                                type=event['type'], data=event['data']))
    drafts = []
    try:
        if data.edit:
            from app.files.attachments import draft_copies
            await draft_copies(db, jobs, scope.user_id, at, copy.id, drafts)
        await db.commit()
    except BaseException:
        for row in drafts:
            await jobs.remove(row)
        raise
    result = Chat.model_validate(copy).model_dump()
    if data.edit:
        result['draft_files'] = [{'id': row.id, 'name': row.name} for row in drafts]
    return result


async def require_choice(db, chat):
    if await db.scalar(select(Run.id).where(Run.chat_id == chat.id, Run.status == 'choosing')):
        raise HTTPException(409, '请先采用一个对比回答')


async def select_version(db, scope, chat_id, version_id):
    chat = await owned(db, scope, chat_id, lock=True)
    await require_choice(db, chat)
    nodes = await tree(db, chat)
    if version_id not in nodes or nodes[version_id][1].role != 'assistant':
        raise HTTPException(404, '版本不存在')
    chain(nodes, version_id)
    chat.head_id = continuation(nodes, version_id)
    await db.execute(delete(Summary).where(Summary.chat_id == chat_id))
    await db.commit()
    return Chat.model_validate(chat)


async def remove_path(db, scope, chat_id, data):
    chat = await owned(db, scope, chat_id, lock=True)
    await require_choice(db, chat)
    nodes = await tree(db, chat)
    path = chain(nodes, chat.head_id)
    if str(data.at_id) not in path:
        raise HTTPException(404, '消息不存在')
    start = path.index(str(data.at_id))
    start -= start % 2  # 整轮删除，不能留下孤立问题
    suffix = set(path[start:])
    protected = set()
    for key, (version, _) in nodes.items():
        if key not in suffix and version.parent_id in suffix:
            protected.update(chain(nodes, version.parent_id))
    removed = [k for k in path[start:] if k not in protected]
    if not removed:
        raise HTTPException(409, '该路径仍有其他版本引用')
    if data.expected is None:
        return {'affected_ids': removed}
    if removed != list(map(str, data.expected)):
        raise HTTPException(409, '删除范围已变化，请重新预览')
    parent = nodes[removed[0]][0].parent_id
    chat.head_id = parent
    if parent and nodes[parent][1].role == 'user':
        sibling = next(v for v, _ in nodes.values() if v.parent_id == parent and v.id not in removed)
        # 原始运行可能拥有共享的问题。删除前先把问题转给保留的回答。
        nodes[parent][1].run_id = nodes[sibling.id][1].run_id
        chat.head_id = continuation(nodes, sibling.id)
    await db.flush()
    run_ids = {nodes[k][1].run_id for k in removed}
    attempts = await db.scalars(select(Run).where(Run.chat_id == chat_id,
                               Run.status.in_(['failed', 'cancelled', 'interrupted'])))
    run_ids.update(r.id for r in attempts if r.body.get('parent_id') in removed)
    # 保留唯一请求键以拒绝旧请求重放，但不保留正文、出处、事件和摘要。
    await db.execute(delete(Summary).where(Summary.chat_id == chat_id))
    await db.execute(delete(Message).where(Message.chat_id == chat_id, Message.run_id.in_(run_ids)))
    await db.execute(delete(Candidate).where(Candidate.run_id.in_(run_ids)))
    await db.execute(delete(RunEvent).where(RunEvent.run_id.in_(run_ids)))
    await db.execute(update(Run).where(Run.chat_id == chat_id, Run.id.in_(run_ids))
                     .values(status='removed', body={}, seq=0))
    await db.commit()
    return {'removed_ids': removed, 'head_id': chat.head_id}
