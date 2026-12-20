"""每个请求使用独立连接，才能验证真实的行锁。仅清理本例创建的随机账号。"""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text

from app.auth.models import User
from app.main import create_app
from app.providers.catalog import Catalog
from app.providers.types import ModelChunk, ModelSpec

pytestmark = pytest.mark.asyncio
ORIGIN = 'http://127.0.0.1:5173'


class LocalModel:
    def __init__(self):
        self.calls = []
        self.waiting = asyncio.Event()
        self.resume = asyncio.Event()
        self.resume.set()
        self.closed = asyncio.Event()
        self.error = None

    async def generate(self, route, messages, *, confirmed):
        assert confirmed and route.answer == 'local/test'
        self.calls.append(messages)
        try:
            yield ModelChunk(text='你')
            self.waiting.set()
            await self.resume.wait()
            if self.error:
                raise self.error
            yield ModelChunk(text='好', usage={'total_tokens': 3})
        finally:
            self.closed.set()


async def login(client, credentials):
    client.cookies.clear()
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    assert (await client.post('/api/auth/register', json=credentials)).status_code == 201
    result = await client.post('/api/auth/login', json=credentials)
    assert result.status_code == 200
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    return result.json()['id']


def body(**changes):
    return dict({'request_id': str(uuid4()), 'text': '问候', 'models': ['local'],
                 'effort': 'auto', 'confirmed': True}, **changes)


def frames(response):
    assert response.status_code == 200, response.text[:200]
    assert response.headers['content-type'].startswith('text/event-stream')
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith('data:')]


@pytest_asyncio.fixture
async def case(credentials, monkeypatch):
    monkeypatch.setenv('JWT_SECRET', 'offline-testing-only-' + uuid4().hex)
    app = create_app(testing=True)
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
                                           verified=True)], configured=True)
    model = app.state.provider = LocalModel()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN,
                                     headers={'Origin': ORIGIN}) as client:
            try:
                uid = await login(client, credentials)
                chat = (await client.post('/api/conversations', json={})).json()['id']
                yield client, f'/api/conversations/{chat}/runs', model, app, uid
            finally:
                model.resume.set()
                async with app.state.sessions.begin() as db:
                    names = [credentials['username'], '乙' + credentials['username']]
                    await db.execute(delete(User).where(User.username.in_(names)))


async def test_t06_01(case):
    client, url, model, app, uid = case
    data = body()
    response = await client.post(url, json=data)
    assert response.status_code == 200, response.text[:200]
    async with app.state.sessions() as db:
        row = (await db.execute(text('SELECT r.chat_id, r.user_id, c.alias FROM runs r '
                                     'JOIN candidates c ON c.run_id=r.id WHERE r.request_id=:id'),
                                {'id': data['request_id']})).one()
        assert tuple(row) == (url.split('/')[3], uid, 'local')
    for invalid in [body(confirmed=False), body(text='   '), body(models=['unknown']), body(user_id=uid)]:
        assert (await client.post(url, json=invalid)).status_code == 422


async def test_t06_02(case):
    client, url, model, app, uid = case
    events = frames(await client.post(url, json=body()))
    assert [e['type'] for e in events] == ['run.started', 'answer.delta', 'answer.delta', 'usage', 'run.completed']
    assert [e['seq'] for e in events] == [1, 2, 3, 4, 5]
    assert len({e['run_id'] for e in events}) == 1
    assert events[1]['candidate_id'] == events[2]['candidate_id'] != None
    assert ''.join(e['data']['text'] for e in events[1:3]) == '你好'
    assert events[3]['data']['total_tokens'] == 3
    assert events[-1]['data']['head_id']
    more = body(text='继续', parent_id=events[-1]['data']['head_id'])
    assert frames(await client.post(url, json=more))[-1]['type'] == 'run.completed'
    assert model.calls[-1] == [{'role': 'user', 'content': '问候'}, {'role': 'assistant', 'content': '你好'},
                               {'role': 'user', 'content': '继续'}]


async def test_t06_03(case):
    client, url, model, app, uid = case
    data = body()
    model.resume.clear()
    first = asyncio.create_task(client.post(url, json=data))
    try:
        await asyncio.wait_for(model.waiting.wait(), 5)
        other = await asyncio.wait_for(client.post(url, json=data), 3)
    finally:
        model.resume.set()
        response = await first
    assert other.status_code == 200 and other.json()['id'] == frames(response)[0]['run_id']
    assert other.json()['status'] == 'running' and other.json()['answer'] == '你'
    again = (await client.post(url, json=data)).json()
    assert again['status'] == 'completed' and again['answer'] == '你好'
    assert len(model.calls) == 1


async def test_t06_04(case):
    client, url, model, app, uid = case
    data = body()
    frames(await client.post(url, json=data))
    changed = await client.post(url, json={**data, 'text': '不同正文'})
    assert changed.status_code == 409 and '请求编号' in changed.json()['message']
    assert (await client.post(url, json=data)).json()['input']['text'] == '问候'
    assert len(model.calls) == 1


async def test_t06_05(case):
    client, url, model, app, uid = case
    chat = (await client.post('/api/conversations', json={})).json()['id']
    model.resume.clear()
    first = asyncio.create_task(client.post(url, json=body()))
    try:
        await asyncio.wait_for(model.waiting.wait(), 5)
        denied = await asyncio.wait_for(client.post(url, json=body()), 2)
        assert denied.status_code == 409
        model.resume.set()
        assert frames(await client.post(f'/api/conversations/{chat}/runs', json=body()))[-1]['type'] == 'run.completed'
    finally:
        model.resume.set()
        await first


async def running(case):
    client, url, model, app, uid = case
    data = body()
    model.resume.clear()
    task = asyncio.create_task(client.post(url, json=data))
    await asyncio.wait_for(model.waiting.wait(), 5)
    run_id = (await client.post(url, json=data)).json()['id']
    return f'/api/runs/{run_id}', task


async def test_t06_06(case, credentials):
    client, url, model, app, uid = case
    path, task = await running(case)
    try:
        own = await client.get(path)
        assert own.status_code == 200 and own.json()['answer'] == '你'
        await login(client, {**credentials, 'username': '乙' + credentials['username']})
        assert (await client.get(path)).status_code == 404
        assert (await client.post(path + '/cancel')).status_code == 404
        assert (await client.post(url, json=body())).status_code == 404
    finally:
        model.resume.set()
        result = await task
    assert frames(result)[-1]['type'] == 'run.completed'


async def test_t06_07(case):
    client, url, model, app, uid = case
    path, task = await running(case)
    try:
        for _ in range(2):
            result = await client.post(path + '/cancel')
            assert result.status_code == 200 and result.json()['status'] == 'cancelled'
        events = frames(await asyncio.wait_for(asyncio.shield(task), 3))
        assert model.closed.is_set()
        assert [e['type'] for e in events] == ['run.started', 'answer.delta', 'run.cancelled']
        saved = (await client.get(path)).json()
        assert saved['answer'] == '你' and saved['seq'] == 3
    finally:
        model.resume.set()
        await task


async def test_t06_08(case):
    client, url, model, app, uid = case
    path, task = await running(case)
    barrier = asyncio.Barrier(2)

    async def stop():
        await barrier.wait()
        return await client.post(path + '/cancel')

    async def complete():
        await barrier.wait()
        model.resume.set()
        return await task

    stopped, response = await asyncio.gather(stop(), complete())
    events = frames(response)
    saved = (await client.get(path)).json()
    assert stopped.status_code == 200 and stopped.json()['status'] == saved['status']
    assert [e['type'] for e in events if e['type'] in ('run.cancelled', 'run.completed')] == ['run.' + saved['status']]
    assert [e['seq'] for e in events] == list(range(1, saved['seq'] + 1))
    assert saved['answer'] == ''.join(e['data']['text'] for e in events if e['type'] == 'answer.delta')


async def test_t06_09(case):
    client, url, model, app, uid = case
    path, task = await running(case)
    task.cancel()  # 中断 HTTP 请求而不发出独立取消请求
    await asyncio.gather(task, return_exceptions=True)
    saved = (await client.get(path)).json()
    assert saved['status'] == 'cancelled' and saved['answer'] == '你'
    assert model.closed.is_set() and not app.state.stops
    model.resume.set()
    assert frames(await client.post(url, json=body(text='下一轮')))[-1]['type'] == 'run.completed'
    assert model.calls[-1] == [{'role': 'user', 'content': '下一轮'}]


async def test_t06_10(case):
    from app.auth.types import Scope
    from app.runs.service import begin
    from app.runs.types import RunInput

    client, url, model, app, uid = case
    async with app.state.sessions() as db:
        old, created = await begin(db, Scope(uid, 'offline'), url.split('/')[3],
                                   RunInput(**body()), app.state.catalog)
    assert created and old.status == 'running'
    restart = create_app(testing=True)
    restart.state.provider = model
    async with restart.router.lifespan_context(restart):
        saved = (await client.get('/api/runs/' + old.id)).json()
        assert saved['status'] == 'interrupted' and not model.calls
        assert '中断' in saved['error']
    assert frames(await client.post(url, json=body()))[-1]['type'] == 'run.completed'


@pytest.mark.parametrize('error', [RuntimeError('token-DO-NOT-LEAK'), TimeoutError('429 token-DO-NOT-LEAK')])
async def test_t06_11(case, error):
    client, url, model, app, uid = case
    model.error = error
    response = await client.post(url, json=body())
    events = frames(response)
    assert events[-1]['type'] == 'run.failed'
    assert 'token-DO-NOT-LEAK' not in response.text and '重试' in events[-1]['data']['message']
    saved = (await client.get('/api/runs/' + events[0]['run_id'])).json()
    assert saved['status'] == 'failed' and saved['error'] == events[-1]['data']['message']
    assert saved['answer'] == '你' and len(model.calls) == 1


async def test_t06_06_stale_workspace(case, credentials):
    client, url, model, app, uid = case
    other = await login(client, {**credentials, 'username': '乙' + credentials['username']})
    other_chat = (await client.post('/api/conversations', json={})).json()['id']
    headers = {'X-Workspace-User': uid}
    assert (await client.post('/api/conversations', json={}, headers=headers)).status_code == 409
    other_url = f'/api/conversations/{other_chat}/runs'
    assert (await client.post(other_url, json=body(), headers=headers)).status_code == 409
    assert not model.calls
    async with app.state.sessions() as db:
        assert await db.scalar(text('SELECT count(*) FROM conversations WHERE user_id=:u'), {'u': other}) == 1


async def test_t06_03_simultaneous(case):
    client, url, model, app, uid = case
    data = body()
    gate = asyncio.Barrier(2)

    async def send():
        await gate.wait()
        return await client.post(url, json=data)

    responses = await asyncio.gather(send(), send())
    stream, replay = sorted(responses, key=lambda r: 'application/json' in r.headers['content-type'])
    assert replay.status_code == 200 and replay.json()['id'] == frames(stream)[0]['run_id']
    assert len(model.calls) == 1


async def test_t06_03_lookup_before_first_event(case, credentials):
    client, url, model, app, uid = case
    data = body()
    events = frames(await client.post(url, json=data))
    path = f"{url}/by-request/{data['request_id']}"
    response = await client.get(path)
    assert response.status_code == 200
    saved = response.json()
    assert saved['id'] == events[0]['run_id'] and saved['answer'] == '你好'
    assert saved['effort'] == 'auto' and saved['usage']['total_tokens'] == 3
    await login(client, {**credentials, 'username': '乙' + credentials['username']})
    assert (await client.get(path)).status_code == 404 and len(model.calls) == 1


async def test_t06_11_empty_answer(case):
    client, url, model, app, uid = case

    async def empty(*args, **kwargs):
        yield ModelChunk(text='', usage={'total_tokens': 7})

    model.generate = empty
    events = frames(await client.post(url, json=body()))
    assert events[-1]['type'] == 'run.failed' and '正文' in events[-1]['data']['message']
    assert (await client.get(url.removesuffix('/runs'))).json()['head_id'] is None


@pytest.mark.parametrize('block', ['answer.delta', 'run.completed'])
async def test_t06_08_cancel_during_commit(case, monkeypatch, block):
    from app.runs import stream

    client, url, model, app, uid = case
    reached, proceed = asyncio.Event(), asyncio.Event()
    original = stream.record
    data = body()

    async def slow_record(sessions, run_id, kind, payload):
        if kind == block:
            reached.set()
            await proceed.wait()
        return await original(sessions, run_id, kind, payload)

    async def bad_close(*args, **kwargs):
        try:
            yield ModelChunk(text='一段')
        except GeneratorExit:
            raise RuntimeError('模拟上游关闭时异常') from None

    monkeypatch.setattr(stream, 'record', slow_record)
    model.generate = bad_close
    task = asyncio.create_task(client.post(url, json=data))
    try:
        await asyncio.wait_for(reached.wait(), 5)
        run_id = (await client.post(url, json=data)).json()['id']
        assert (await client.post('/api/runs/' + run_id + '/cancel')).json()['status'] == 'cancelled'
    finally:
        proceed.set()
        response = await task
    events = frames(response)
    assert [e['type'] for e in events if e['type'].startswith('run.')]==['run.started', 'run.cancelled']


async def test_t06_08_cancel_after_completion(case):
    client, url, model, app, uid = case
    events = frames(await client.post(url, json=body()))
    result = (await client.post('/api/runs/' + events[0]['run_id'] + '/cancel')).json()
    assert result['status'] == 'completed' and result['seq'] == events[-1]['seq']


async def test_search_snapshot(case):
    from test_search import NewsModel, OfflineSearch, RESULTS
    from test_single import request_tool
    from app.runs.models import Citation

    client, url, _, app, _ = case
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
                                          verified=True, tools=True)], configured=True)
    app.state.provider = NewsModel(request_tool('search_public', query='北京 天气'))
    app.state.search = OfflineSearch(RESULTS)
    data = body(text='北京天气')
    events = frames(await client.post(url, json=data))
    assert events[-1]['type'] == 'run.completed'
    trace = [e for e in events if e['type'].startswith(('tool.', 'node.')) or e['type'] == 'citation']
    replay = (await client.post(url, json=data)).json()
    assert trace and replay['trace'] == trace
    assert (await client.get('/api/runs/' + replay['id'])).json()['trace'] == trace
    assert app.state.search.calls == ['北京 天气']
    async with app.state.sessions() as db:
        rows = await db.scalars(select(Citation.source).where(Citation.candidate_id == replay['candidate_id']))
        assert {row['url'] for row in rows} == {r['url'] for r in RESULTS}
