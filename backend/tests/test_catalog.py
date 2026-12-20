import json
from datetime import datetime
from io import BytesIO

import pytest
from sqlalchemy import update

from app.chat.models import Conversation
from app.providers.types import ModelChunk
from test_branches import send
from test_runs import case, login

pytestmark = pytest.mark.asyncio
BASE = '/api/conversations'


async def listed(client, **params):
    response = await client.get(BASE, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_t13_01(case, monkeypatch):
    from app.chat import catalog
    client, url = case[:2]
    def fail(text):
        raise TimeoutError
    monkeypatch.setattr(catalog, 'make_title', fail)
    first = await send(case, '我想学习中文编程')
    assert (await listed(client))['items'][0]['title'] == '我想学习中文编程'
    assert (await client.post(url[:-5] + '/update', json={'title': '第一课', 'model_alias': 'local'})).is_success
    await send(case, '标题不再覆盖', first)
    row = (await listed(client))['items'][0]
    assert row['title'] == '第一课' and row['model_alias'] == 'local'


async def test_t13_02(case, credentials):
    client, url = case[:2]
    await send(case, '正文标记')
    base = url[:-5]
    await client.post(base + '/update', json={'title': '分类标记'})
    await client.post(BASE, json={'temporary': True})
    for term in ('分类标记', '正文标记'):
        assert [r['id'] for r in (await listed(client, q=term))['items']] == [base.split('/')[-1]]
    assert len((await listed(client))['items']) == 1
    await client.post(base + '/trash')
    assert not (await listed(client, q='正文标记'))['items']
    assert len((await listed(client, view='trash'))['items']) == 1
    await login(client, {**credentials, 'username': '乙' + credentials['username']})
    assert not (await listed(client, view='trash'))['items']
    assert (await client.get(base + '/export/json')).status_code == 404


async def test_t13_03(case):
    client, url, _, app, owner = case
    for _ in range(4):
        await client.post(BASE, json={})
    await client.post(url[:-5] + '/update', json={'pinned': True})
    async with app.state.sessions.begin() as db:
        await db.execute(update(Conversation).where(Conversation.user_id == owner).values(created_at=datetime(2026, 1, 1)))
    ids, cursor = [], ''
    for _ in range(4):
        page = await listed(client, cursor=cursor, limit=2)
        ids.extend(row['id'] for row in page['items'])
        cursor = page['next_cursor']
        if not cursor:
            break
    assert not cursor and len(set(ids)) == len(ids) == 5 and ids[0] == url.split('/')[3]


@pytest.mark.parametrize('kind', ['md', 'json', 'pdf'])
async def test_t13_09(case, kind):
    client, url, model = case[:3]
    async def alternate(*args, **kwargs):
        yield ModelChunk(text='未选版本')
    head = await send(case, '中文导出验证')
    model.generate = alternate
    await send(case, '中文导出验证', head, regenerate_id=head)
    await client.post(url[:-5] + '/select', json={'version_id': head})
    result = await client.get(url[:-5] + '/export/' + kind)
    assert result.status_code == 200
    if kind == 'pdf':
        from pypdf import PdfReader
        content = ''.join(p.extract_text() for p in PdfReader(BytesIO(result.content)).pages)
    else:
        content = result.content.decode('utf8')
    assert '中文导出验证' in content and '你好' in content
    assert not any(secret in content for secret in ('未选版本', 'request_id', 'candidate_id', 'api_key', 'system_prompt', 'storage/'))
    if kind == 'json':
        assert set(json.loads(content)[0]) == {'role', 'content'}


async def test_batch_recycle(case):
    client, url = case[:2]
    other = (await client.post(BASE, json={})).json()['id']
    ids = [other, url.split('/')[3]]
    await client.post(url[:-5] + '/update', json={'folder': '作业', 'favorite': True, 'archived': True})
    assert len((await listed(client, view='archive'))['items']) == 1
    assert len((await listed(client, view='favorites'))['items']) == 1
    assert len((await listed(client, folder='作业', view='archive'))['items']) == 1
    assert (await client.post(BASE + '/batch-trash', json={'ids': ids})).is_success
    assert len((await listed(client, view='trash'))['items']) == 2
    assert (await client.post(BASE + '/empty', json={'confirmed': False})).status_code == 422
    assert (await client.post(BASE + '/empty', json={'confirmed': True})).json()['removed'] == 2
