import asyncio
import threading
from datetime import timedelta

import pytest
from test_runs import case, login
from test_context import temporary

pytestmark = pytest.mark.asyncio
URL = '/api/files'


async def test_t14_01(tmp_path):
    from app.files.storage import Storage
    store = Storage(tmp_path)

    async def chunks(data):
        yield data[:1]
        yield data[1:]

    keys = [store.key() for _ in range(2)]
    for key, data in zip(keys, [b'first', b'second']):
        await store.put(key, chunks(data))
    assert keys[0] != keys[1]
    assert b''.join([chunk async for chunk in store.open(keys[0])]) == b'first'
    with pytest.raises(ValueError):
        await store.delete('../outside')

    async def broken():
        yield b'partial'
        raise ConnectionError

    with pytest.raises(ConnectionError):
        await store.put(store.key(), broken())
    assert len(list(tmp_path.iterdir())) == 2


async def upload(case, name='讲义.txt', data=b'lecture', chat=None):
    url = URL + (f'?chat_id={chat}' if chat else '')
    response = await case[0].post(url, files={'files': (name, data)})
    assert response.status_code == 202, response.text
    return response.json()['items'][0]


async def finished(case, item, state='ready'):
    async with asyncio.timeout(8):
        while True:
            response = await case[0].get(f"{URL}/{item['id']}")
            assert response.is_success, response.text
            row = response.json()
            if row['status'] not in ('queued', 'running'):
                assert row['status'] == state, row
                return row
            await asyncio.sleep(.02)


async def test_t14_02(case):
    response = await case[0].post(URL, files={'files': ('bad.pdf', b'not pdf')})
    assert response.status_code == 422
    assert not list(case[3].state.files.store.root.glob('*'))


@pytest.mark.parametrize('name,mb', [('x.png',10), ('x.pdf',50), ('x.py',5),
                                    ('x.zip',50), ('x.wav',50), ('x.mp4',100)])
async def test_t14_03(case, name, mb):
    from app.files.limits import Batch
    from fastapi import HTTPException
    batch = Batch(case[3].state.settings)
    batch.add(name, mb * 1_000_000)
    with pytest.raises(HTTPException) as error:
        batch.add(name, 1)
    assert error.value.status_code == 413


async def test_t14_04(case):
    files = [('files', ('a.txt', b'x'))] * 10
    result = await case[0].post(URL, files=files)
    assert result.status_code == 202
    assert len({i['id'] for i in result.json()['items']}) == 10
    assert (await case[0].post(URL, files=files + files[:1])).status_code == 413
    for item in result.json()['items']:
        await finished(case, item)


async def test_t14_05(case):
    from app.files.limits import Batch
    from fastapi import HTTPException
    settings = case[3].state.settings
    batch = Batch(settings)
    for _ in range(100):
        batch.add('x.mp4', 1_000_000)
    with pytest.raises(HTTPException) as error:
        batch.add('y.txt', 1)
    assert error.value.status_code == 413
    settings.batch_bytes = 10
    response = await case[0].post(URL, files=[('files', ('a.txt', b'12345')),
                                             ('files', ('b.txt', b'123456'))], headers={'Content-Length':'1'})
    assert response.status_code == 413
    assert not list(case[3].state.files.store.root.glob('*'))


async def test_t14_06(case, credentials):
    client = case[0]
    item = await finished(case, await upload(case))
    url = URL + '/' + item['id']
    assert (await client.get(url + '/download')).content == b'lecture'
    await login(client, {**credentials, 'username':'乙' + credentials['username']})
    for suffix in ('', '/download', '/preview'):
        assert (await client.get(url + suffix)).status_code == 404
    assert (await client.post(url + '/cancel')).status_code == 404


@pytest.mark.parametrize('cancel', [False, True], ids=['t14_07', 't14_08'])
async def test_worker(case, monkeypatch, cancel):
    started, resume = threading.Event(), threading.Event()
    jobs = case[3].state.files
    parse = jobs.parse
    def blocked(*args):
        started.set()
        resume.wait(5)
        return parse(*args)
    monkeypatch.setattr(jobs, 'parse', blocked)
    item = await upload(case)
    url = URL + '/' + item['id']
    try:
        assert item['status'] == 'queued' and await asyncio.to_thread(started.wait, 2)
        assert (await case[0].get(url)).json()['status'] == 'running'
        assert (await case[0].get('/api/health')).is_success
        if cancel:
            assert (await case[0].post(url + '/cancel')).is_success
    finally:
        resume.set()
    await finished(case, item, 'cancelled' if cancel else 'ready')
    if cancel:
        assert not (await case[0].get(url + '/download')).is_success


async def test_t14_09(case, monkeypatch):
    jobs = case[3].state.files
    with monkeypatch.context() as m:
        def fail(*args):
            raise ValueError('损坏的文件')
        m.setattr(jobs, 'parse', fail)
        item = await finished(case, await upload(case), 'failed')
        assert item['error']
    url = URL + '/' + item['id'] + '/retry'
    assert (await case[0].post(url)).is_success
    await finished(case, item)
    assert (await case[0].post(url)).status_code == 409


async def test_t14_10(case):
    from app.files.models import Upload
    item = await finished(case, await upload(case))
    jobs = case[3].state.files
    async with case[3].state.sessions() as db:
        expires = (await db.get(Upload, item['id'])).created_at + timedelta(hours=24)
    assert await jobs.expire(expires - timedelta(seconds=1)) == []
    assert await jobs.expire(expires) == [item['id']]
    assert (await case[0].get(URL + '/' + item['id'])).status_code == 404


async def test_idle_file_expiry_at_fractional_deadline(case):
    chat = await temporary(case)
    item = await finished(case, await upload(case, chat=chat))
    store = case[3].state.temporary
    store.chats[chat].touched = 16376.0000123
    store.expire(16376.0000123 + 1800)
    assert chat not in store.chats and item['id'] not in case[3].state.files.local


@pytest.mark.parametrize('temp', [True, False])
async def test_busy_file_does_not_block_revocation(case, monkeypatch, temp):
    from pathlib import Path
    from app.chat.trash import utcnow
    chat = await temporary(case) if temp else None
    item = await finished(case, await upload(case, chat=chat))
    jobs = case[3].state.files
    folder = (jobs.transient if temp else jobs.store).root
    unlink = Path.unlink
    def locked(path, *args, **kwargs):
        if path.parent == folder:
            raise PermissionError('文件被占用')
        return unlink(path, *args, **kwargs)
    with monkeypatch.context() as m:
        m.setattr(Path, 'unlink', locked)
        if temp:
            assert (await case[0].post('/api/auth/logout')).is_success
            assert (await case[0].get('/api/auth/me')).status_code == 401
        else:
            await jobs.expire(utcnow() + timedelta(hours=25))
            assert (await case[0].get(URL + '/' + item['id'])).status_code == 404
    await jobs.retry_removals()
    assert not list(folder.glob('*'))


async def test_t14_11(case):
    chat = await temporary(case)
    item = await finished(case, await upload(case, chat=chat))
    assert (await case[0].post(f'/api/conversations/{chat}/close')).is_success
    assert (await case[0].get(URL + '/' + item['id'])).status_code == 404
    assert not list(case[3].state.files.transient.root.glob('*'))
