import pytest
from sqlalchemy import select

from app.chat.models import Conversation
from app.runs.models import Run
from test_branches import send
from test_runs import body, case, frames
from test_single import DirectModel, scenario

pytestmark = pytest.mark.asyncio


async def test_t11_01(case):
    head = await send(case, '代号：知舟')
    await send(case, '代号是什么', head)
    assert '知舟' in case[2].calls[-1][0]['content']


async def test_t11_02():
    from app.memory.context import thread_id
    ctx, _ = scenario(DirectModel())
    first = thread_id(ctx)
    ctx.candidate_id = 'other'
    second = thread_id(ctx)
    ctx.chat.id = 'other-chat'
    assert len({first, second, thread_id(ctx)}) == 3


def long_context():
    ctx, _ = scenario(DirectModel())
    ctx.history = [{'role': 'user', 'content': '早期' * 80}, {'role': 'assistant', 'content': '回答' * 30},
                   {'role': 'user', 'content': '最近问题'}, {'role': 'assistant', 'content': '最近回答'}]
    return ctx


async def test_t11_03():
    from app.memory.context import build_context, cost
    ctx = long_context()
    messages = await build_context(ctx, 240, 50)
    assert cost(messages) + 50 <= 240 and messages[-2:] == ctx.history[-2:]
    assert '摘要' in messages[0]['content'] and len(ctx.history) == 4


async def test_oversized_recent_context():
    from app.memory.context import build_context, cost
    ctx = long_context()
    ctx.history[-1]['content'] = '长' * 120 + '最后标记'
    prompt = await build_context(ctx, 240, 50)
    assert ctx.warning and cost(prompt) <= 190
    assert '最后标记' in prompt[-1]['content'] and '早期' not in repr(prompt)


async def test_t11_04(monkeypatch):
    from app.memory import context
    def fail(*args):
        raise TimeoutError
    monkeypatch.setattr(context, 'summarize', fail)
    ctx = long_context()
    assert await context.build_context(ctx, 240, 50) == ctx.history[-2:]
    assert ctx.warning and len(ctx.history) == 4


async def test_t11_05(case):
    from app.memory.context import build_context
    ctx = long_context()
    ctx.chat.id = case[1].split('/')[3]
    ctx.scope = type(ctx.scope)(case[-1], 'session')
    ctx.sessions = case[3].state.sessions
    ctx.history[0]['content'] = '旧版标记-X42' * 80
    assert '旧版标记-X42' in (await build_context(ctx, 240, 50))[0]['content']
    ctx.history[0]['content'] = '修订标记-Y53' * 80
    updated = await build_context(ctx, 240, 50)
    assert '旧版标记-X42' not in repr(updated) and '修订标记-Y53' in repr(updated)


async def test_t11_06(case):
    from app.auth.types import Scope
    from app.chat.history import path
    head = await send(case, '重建对话')
    async with case[3].state.sessions() as db:
        restored = await path(db, Scope(case[-1], 'new'), case[1].split('/')[3], head)
    assert [m['content'] for m in restored] == ['重建对话', '你好']


async def temporary(case):
    created = await case[0].post('/api/conversations', json={'temporary': True})
    assert created.status_code == 201 and created.json()['temporary']
    return created.json()['id']


async def test_t11_07(case):
    client, _, model, app, owner = case
    chat = await temporary(case)
    url = f'/api/conversations/{chat}/runs'
    data = body(text='临时代号')
    events = frames(await client.post(url, json=data))
    assert (await client.post(url, json=data)).json()['id'] == events[0]['run_id']
    await send((client, url), '继续', events[-1]['data']['head_id'])
    assert len(model.calls) == 2 and '临时代号' in repr(model.calls[-1])
    async with app.state.sessions() as db:
        assert await db.get(Conversation, chat) is None
        assert await db.scalar(select(Run.id).where(Run.user_id == owner)) is None


@pytest.mark.parametrize('method', ['close', 'logout', 'idle'])
async def test_t11_08(case, method):
    chat = await temporary(case)
    client, _, _, app, _ = case
    url = f'/api/conversations/{chat}'
    await send((client, url + '/runs'), '临时')
    store = app.state.temporary
    item = store.chats[chat]
    store.expire(item.touched + 29 * 60)
    assert chat in store.chats and item.history
    if method == 'idle':
        store.expire(item.touched + 30 * 60)
    else:
        target = '/api/auth/logout' if method == 'logout' else url + '/close'
        assert (await client.post(target)).is_success
    assert chat not in store.chats and not item.history and not item.runs
