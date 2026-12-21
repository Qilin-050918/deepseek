"""T27：真实 HTTP 和隔离 MySQL，只有外部缓存与对象服务使用故障替身。"""
import asyncio
from io import BytesIO
from time import time

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import LoginSession
from app.files.models import Upload
from test_memories import index, remember, recall, PREF
from test_runs import case, login, running, frames, body
from test_uploads import upload, finished, URL

pytestmark = pytest.mark.asyncio


class Shared:
    def __init__(self):
        self.values = {}
        self.expiry = {}
        self.down = False

    async def aclose(self):
        self.down = True

    async def get(self, key):
        if self.down:
            raise ConnectionError
        return self.values.get(key)

    async def set(self, key, value, *, ex):
        if self.down:
            raise ConnectionError
        self.values[key] = value
        self.expiry[key] = time() + ex

    async def eval(self, script, count, key, limit, member):
        if self.down:
            raise ConnectionError
        attempts = self.values.setdefault(key, set())
        if len(attempts) >= limit:
            return 0
        attempts.add(member)
        return 1


@pytest.fixture
def shared(case):
    from app.infra.cache import Cache
    server = Shared()
    case[3].state.cache = Cache(server)
    return server


@pytest.mark.parametrize('offline', [False, True], ids=['t27_01','t27_02'])
async def test_cache_down(case, shared, offline, monkeypatch):
    client, _, _, app, uid = case
    cookie = client.cookies['session']
    async with app.state.sessions() as db:
        session = await db.scalar(select(LoginSession).where(LoginSession.user_id == uid))
    shared.down = offline
    assert (await client.post('/api/auth/logout')).status_code == 204
    client.cookies.set('session', cookie)
    if not offline:
        assert next(v for k,v in shared.expiry.items() if session.id in k) >= session.expires_at
    assert (await client.get('/api/auth/me')).status_code == 401
    async def unavailable(*args, **kwargs):
        raise OperationalError(None, None, RuntimeError())
    with monkeypatch.context() as m:
        m.setattr(AsyncSession, 'get', unavailable)
        assert (await client.get('/api/auth/me')).status_code == (503 if offline else 401)


async def test_t27_03_global_window(case, shared, credentials):
    from app.infra.cache import Cache
    client, _, _, app, _ = case
    app.state.settings.login_limit = 2
    for status in (401,401,429):
        app.state.cache = Cache(shared)
        app.state.login_attempts = {}  # 不同进程没有共享的 Python 字典
        reply = await client.post('/api/auth/login', json={**credentials, 'password':'wrong-password'})
        assert reply.status_code == status
    shared.down = True
    assert (await client.post('/api/auth/login', json=credentials)).status_code == 503


async def test_t27_04_stale_cache(case, shared, index):
    key = await remember(case)
    assert await recall(case[0]) == [PREF]
    assert key in repr(shared.values) and PREF not in repr(shared.values)
    result = await case[0].post('/api/memories/'+key, json={'text':'新偏好','confirmed':True})
    assert result.is_success
    assert await recall(case[0]) == ['新偏好']
    assert (await case[0].post('/api/memories/'+key+'/delete', json={'confirmed':True})).is_success
    assert await recall(case[0]) == []


@pytest.mark.parametrize('offline',[False,True])
async def test_t27_05_cross_process_cancel(case, shared, offline):
    client, _, model, app, _ = case
    shared.down = offline
    path, task = await running(case)
    app.state.stops.clear()  # 接收取消请求的进程没有持有原 stop 事件
    try:
        assert (await client.post(path+'/cancel')).json()['status'] == 'cancelled'
        events = frames(await asyncio.wait_for(asyncio.shield(task), 3))
        assert [e['type'] for e in events] == ['run.started','answer.delta','run.cancelled']
        assert model.closed.is_set() and len(model.calls) == 1
        if not offline:
            assert any(path.split('/')[-1] in k for k in shared.values)
    finally:
        model.resume.set()
        await task


class Bucket:
    def __init__(self):
        self.data = {}
        self.reads = 0

    def put_object(self, bucket, key, stream, length):
        self.data[key] = stream.read(length)

    def get_object(self, bucket, key):
        self.reads += 1
        return BytesIO(self.data[key])

    def remove_object(self, bucket, key):
        self.data.pop(key, None)


@pytest.fixture
def objects(case):
    from app.infra.objects import MinioStorage
    service = Bucket()
    case[3].state.files.objects = MinioStorage(service, 'private')
    return service


async def test_t27_06_switch_and_restore(case, objects):
    client, url, model, app, _ = case
    old = await finished(case, await upload(case))
    app.state.settings.write_backend = 'minio'
    item = await finished(case, await upload(case, data=b'new-lecture'))
    async with app.state.sessions() as db:
        assert (await db.get(Upload, old['id'])).backend == 'local'
        assert (await db.get(Upload, item['id'])).backend == 'minio'
    assert len(objects.data) == 2
    app.state.settings.write_backend = 'local'
    for row, expected in ((old,b'lecture'), (item,b'new-lecture')):
        assert (await client.get(f"{URL}/{row['id']}/download")).content == expected
    result = frames(await client.post(url,json=body(attachment_ids=[item['id']])))
    assert result[-1]['type']=='run.completed' and 'new-lecture' in repr(model.calls)


async def test_t27_07_owner_first(case, objects, credentials):
    case[3].state.settings.write_backend = 'minio'
    row = await finished(case, await upload(case))
    await login(case[0], {**credentials,'username':'乙'+credentials['username']})
    objects.reads = 0
    assert (await case[0].get(f"{URL}/{row['id']}/download")).status_code == 404
    assert objects.reads == 0


@pytest.mark.parametrize('address', ['127.0.0.1:3306/agent_chat', 'db:3306/agent_chat_test',
                                     'remote.invalid:3306/zhizhou_stack', 'db:3306/zhizhou_stack?db=other'])
async def test_stack_rejects_other_databases(address):
    from scripts.stack_db import check_url
    with pytest.raises(ValueError):
        check_url('mysql+asyncmy://zz_app:' + 'a' * 64 + '@' + address)


async def test_minio_document_is_persistent(case, objects):
    from test_index import library, add
    case[3].state.settings.write_backend = 'minio'
    kb = await library(case)
    assert (await add(case, kb))['status'] == 'ready'


async def test_only_one_worker_recovers_live_database(case):
    from app.infra.cache import recovery_owner
    sessions = case[3].state.sessions
    async with recovery_owner(sessions) as first:
        assert first
        async with recovery_owner(sessions) as second:
            assert not second
    async with recovery_owner(sessions) as restarted:
        assert restarted


async def test_recovery_leader_exit_does_not_interrupt_peer(case):
    from app.infra.cache import recovery_owner
    sessions = case[3].state.sessions
    first = recovery_owner(sessions)
    assert await first.__aenter__()
    async with recovery_owner(sessions) as peer:
        assert not peer
        await first.__aexit__(None, None, None)
        async with recovery_owner(sessions) as late:
            assert not late


@pytest.mark.parametrize('remove', [False, True])
async def test_single_rechecks_memory_after_decision(case, shared, index, remove):
    from app.providers.catalog import Catalog
    from app.providers.types import ModelSpec
    from test_single import ScriptedModel, request_tool
    client, url, _, app, _ = case
    key = await remember(case)
    assert await recall(client) == [PREF]
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
                                           verified=True, tools=True)], configured=True)
    class Revoking(ScriptedModel):
        async def decide(self, *args, **kwargs):
            decision = await super().decide(*args, **kwargs)
            if len(self.inputs)==2:
                result = await client.post('/api/memories/'+key+('/delete' if remove else ''),
                    json={'confirmed':True} if remove else {'confirmed':True, 'text':'新偏好'})
                assert result.is_success
            return decision

        async def generate(self, route, messages, **kwargs):
            self.after = messages
            async for part in super().generate(route, messages, **kwargs):
                yield part
    provider = app.state.provider = Revoking(request_tool('recall_memory', query='学习偏好'))
    events = frames(await client.post(url,json=body()))
    assert PREF in repr(provider.inputs[1])
    assert PREF not in repr(getattr(provider,'after',None)) and '失效' in repr(events)


async def test_remote_cancel_after_image_encoding(case, shared, monkeypatch):
    from app.media import vision
    from test_vision import picture, Vision
    from app.runs import stream
    from app.runs.models import Run
    client, url, _, app, _ = case
    app.state.vision = Vision()
    item = await finished(case, await upload(case,'demo.png',picture('blue')))
    from app.files import storage
    original = storage.on_disk
    async def cancel_after(*args):
        encoded = await original(*args)
        async with app.state.sessions() as db:
            rid = await db.scalar(select(Run.id).where(Run.user_id==case[4], Run.status=='running'))
        await stream.record(app.state.sessions, rid, 'run.cancelled', {})
        return encoded
    monkeypatch.setattr(storage,'on_disk',cancel_after)
    events = frames(await client.post(url,json=body(attachment_ids=[item['id']],vision_confirmed=True)))
    assert not app.state.vision.calls and events[-1]['type']=='run.cancelled'


async def test_minio_unavailable_retry_does_not_stick(case, objects):
    state = case[3].state
    state.settings.write_backend = 'minio'
    item = await finished(case, await upload(case))
    async with state.sessions.begin() as db:
        row = await db.get(Upload,item['id'])
        row.status = 'failed'
    state.files.objects = None
    assert (await case[0].post(URL+'/'+item['id']+'/retry')).is_success
    await asyncio.gather(*list(state.files.tasks.values()))
    assert (await case[0].get(URL+'/'+item['id'])).json()['status']=='failed'
