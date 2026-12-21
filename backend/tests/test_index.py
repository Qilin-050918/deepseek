import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import update
from test_runs import case, login
from test_uploads import finished, upload

URL = '/api/knowledge-bases'
pytestmark = pytest.mark.asyncio


async def library(case, name='课本'):
    response = await case[0].post(URL, json={'name': name})
    assert response.status_code == 201, response.text
    return response.json()['id']


async def add(case, kb, data=b'ORANGE-72', name='a.txt'):
    file = await finished(case, await upload(case, name, data))
    response = await case[0].post(f'{URL}/{kb}/documents', json={'file_id': file['id']})
    assert response.is_success, response.text
    return response.json()


async def test_t16_01(case, credentials):
    key = await library(case)
    url = f'{URL}/{key}'
    result = (await case[0].post(url, json={'name':'新名字'})).json()
    assert result['id'] == key and result['name'] == '新名字'
    await login(case[0], {**credentials, 'username':'乙' + credentials['username']})
    assert (await case[0].post(url, json={'name':'乙'})).status_code == 404
    assert (await case[0].post(url + '/delete', json={'confirmed':True})).status_code == 404
    assert (await case[0].get(URL)).json()['items'] == []


async def test_t16_02(case):
    from app.files.models import Upload
    keys = [await library(case, name) for name in ('一', '二')]
    files = [await finished(case, await upload(case)) for _ in range(2)]
    # 仅替换已核验测试账号的计费字节数，不实际分配 GB 级文件。
    async with case[3].state.sessions.begin() as db:
        await db.execute(update(Upload).where(Upload.user_id == case[-1]).values(size=500_000_000))
    calls = [case[0].post(f'{URL}/{k}/documents', json={'file_id': f['id']}) for k,f in zip(keys, files)]
    assert all(r.is_success for r in await asyncio.gather(*calls))
    extra = await finished(case, await upload(case, data=b'x'))
    assert (await case[0].post(f'{URL}/{keys[0]}/documents', json={'file_id':extra['id']})).status_code == 413
    assert (await case[0].get(URL)).json()['used'] == 1_000_000_000


async def test_t16_03():
    from app.kb.index import split
    text = ''.join(chr(0x4e00 + i) for i in range(1501))
    a,b,c = split(text)
    assert [len(a),len(b),len(c)] == [800,800,101]
    assert a[-100:] == b[:100] and b[-100:] == c[:100]


async def test_t16_04():
    from app.kb.index import split
    assert split('文' * 800) == ['文' * 800]


async def test_t16_05(case, monkeypatch):
    kb = await library(case)
    doc = await add(case, kb, b'\n'.join([b'ORANGE'] * 80))
    index = case[3].state.knowledge
    original = index.embed
    count = 0
    def intermittent(texts):
        nonlocal count
        count += len(texts)
        if count > 32:
            raise RuntimeError('模拟中断')
        return original(texts)
    monkeypatch.setattr(index, 'embed', intermittent)
    response = await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/retry")
    assert response.json()['status'] == 'failed' and response.json()['version'] == doc['version'] == 1
    assert count > 32


async def test_t16_06(case, monkeypatch):
    kb = await library(case)
    index = case[3].state.knowledge
    with monkeypatch.context() as m:
        m.setattr(index, 'embed', lambda texts: [])
        doc = await add(case, kb)
        assert doc['status'] == 'failed' and doc['version'] == 0
    result = (await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/retry")).json()
    assert result['version'] == 1 and result['status'] == 'ready'
    assert index.collection(index.model).count() == 1


async def test_t16_07(case):
    kb = await library(case)
    doc = await add(case, kb)
    index = case[3].state.knowledge
    old = index.model
    index.model = 'offline-3'
    index.embed = lambda texts: [[1.,0.,0.] for _ in texts]
    result = (await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/retry")).json()
    assert result['version'] == 2 and result['model'] != old
    assert len(index.collection(index.model).get(include=['embeddings'])['embeddings'][0]) == 3


async def test_binding_and_cleanup(case):
    kb = await library(case)
    base = case[1][:-5]
    assert (await case[0].post(base + '/knowledge', json={'kb_id':kb})).status_code == 409
    doc = await add(case, kb)
    assert (await case[0].post(base + '/knowledge', json={'kb_id':kb})).is_success
    assert (await case[0].get(base + '/history')).json()['kb_id'] == kb
    assert (await case[0].post(f'{URL}/{kb}/delete', json={'confirmed':True})).is_success
    assert (await case[0].get(base + '/history')).json()['kb_id'] is None
    assert (await case[0].get('/api/files/' + doc['file_id'])).status_code == 404
