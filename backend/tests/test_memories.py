import pytest
import pytest_asyncio

from test_branches import send
from test_runs import case, login
from test_context import temporary

pytestmark = pytest.mark.asyncio
URL = '/api/memories'
PREF = '甲独有：学习时喜欢 Python 示例'


@pytest_asyncio.fixture
async def index(case):
    from app.memory.vectors import Vectors
    vectors = Vectors(None, embed=lambda texts: [[1., 0., 0.] for _ in texts])
    case[3].state.vectors = vectors
    yield vectors
    vectors.client.delete_collection(vectors.name)


async def remember(case):
    response = await case[0].post(URL, json={'text': PREF, 'confirmed': True})
    assert response.status_code == 201, response.text
    return response.json()['id']


async def recall(client):
    response = await client.post(URL + '/recall', json={'query': '学习偏好'})
    assert response.status_code == 200
    return response.json()['items']


async def test_t12_01(case):
    await send(case, PREF)
    client = case[0]
    assert (await client.post(URL, json={'text': PREF})).status_code == 422
    assert (await client.get(URL)).json()['items'] == []


async def test_t12_02(case, index):
    await remember(case)
    client = case[0]
    other = (await client.post('/api/conversations', json={})).json()['id']
    assert other not in case[1]
    assert await recall(client) == [PREF]


async def test_memory_tool(case, index):
    from test_single import ScriptedModel, request_tool
    from app.providers.types import ModelSpec
    from app.providers.catalog import Catalog
    await remember(case)
    app = case[3]
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
                                          tools=True, verified=True)], configured=True)
    model = app.state.provider = ScriptedModel(request_tool('recall_memory', query='学习偏好'))
    other = (await case[0].post('/api/conversations', json={})).json()['id']
    await send((case[0], f'/api/conversations/{other}/runs'), '我有什么学习偏好？')
    assert PREF in model.inputs[1][-1]['content']
    chat = await temporary(case)
    await send((case[0], f'/api/conversations/{chat}/runs'), '我有什么学习偏好？')
    assert 'recall_memory' not in model.offered[-1] and PREF not in repr(model.inputs[-1])


async def test_t12_03(case, index, credentials):
    key = await remember(case)
    await login(case[0], {**credentials, 'username': '乙' + credentials['username']})
    assert await recall(case[0]) == []
    assert (await case[0].post(f'{URL}/{key}/delete', json={'confirmed': True})).status_code == 404


async def test_t12_04(case, index, monkeypatch):
    key = await remember(case)
    old = index.query(case[-1], '学习')
    response = await case[0].post(f'{URL}/{key}', json={'text': '使用中文示例', 'confirmed': True})
    assert response.is_success
    assert await recall(case[0]) == ['使用中文示例']
    monkeypatch.setattr(index, 'query', lambda *args: old)
    assert await recall(case[0]) == []


async def test_t12_05(case, index, monkeypatch):
    key = await remember(case)
    def unavailable(*args):
        raise ConnectionError('不可用')
    with monkeypatch.context() as m:
        m.setattr(index, 'replace', unavailable)
        result = await case[0].post(f'{URL}/{key}/delete', json={'confirmed': True})
        assert result.json()['pending'] and index.query(case[-1], '学习')
        assert await recall(case[0]) == []
    assert (await case[0].post(URL + '/sync')).json()['pending'] == 0
    assert index.query(case[-1], '学习') == []


async def test_t12_06(case, index, monkeypatch):
    await remember(case)
    calls = []
    monkeypatch.setattr(index, 'query', lambda *args: calls.append('read'))
    monkeypatch.setattr(index, 'replace', lambda *args: calls.append('write'))
    chat = await temporary(case)
    await send((case[0], f'/api/conversations/{chat}/runs'), '请记住我的偏好')
    assert calls == [] and PREF not in repr(case[2].calls)


async def test_t12_07(case, index):
    from datetime import timedelta
    from app.chat.trash import purge_due, utcnow
    await remember(case)
    await case[0].post(case[1][:-5] + '/trash')
    async with case[3].state.sessions() as db:
        assert await purge_due(db, utcnow() + timedelta(days=31), case[-1]) == 1
    assert await recall(case[0]) == [PREF]
