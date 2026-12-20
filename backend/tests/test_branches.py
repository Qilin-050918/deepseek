from datetime import timedelta

import pytest
from sqlalchemy import select

from app.chat.models import Conversation
from app.runs.models import Run
from test_runs import body, case, frames, login

pytestmark = pytest.mark.asyncio


async def send(case, text, parent=None, **changes):
    client, url = case[:2]
    events = frames(await client.post(url, json=body(text=text, parent_id=parent, **changes)))
    assert events[-1]['type'] == 'run.completed', events[-1]
    return events[-1]['data']['head_id']


async def history(case, chat=None):
    client, url = case[:2]
    path = f'/api/conversations/{chat}' if chat else url[:-5]
    result = await client.get(path + '/history')
    assert result.status_code == 200, result.text
    return result.json()['turns']


async def seed(case):
    head = None
    for text in ['甲一', '甲二', '甲三']:
        head = await send(case, text, head)
    return await history(case)


async def test_t10_01(case):
    a = await send(case, '原问题')
    b = await send(case, '原问题', a, regenerate_id=a)
    rows = await history(case)
    assert len(rows) == 1 and rows[0]['answer'] == '你好'
    assert set(rows[0]['versions']) == {a, b} and a != b
    assert case[2].calls[-1] == [{'role': 'user', 'content': '原问题'}]


async def test_t10_02(case):
    rows = await seed(case)
    result = await case[0].post(case[1][:-5] + '/fork', json={'at_id': rows[1]['head_id']})
    assert result.status_code == 201
    copied = await history(case, result.json()['id'])
    assert [t['input']['text'] for t in copied] == ['甲一', '甲二']
    assert not {r['id'] for r in rows}.intersection(t['id'] for t in copied)
    assert copied[1]['input']['parent_id'] == copied[0]['head_id'] != rows[0]['head_id']


async def test_t10_03(case):
    rows = await seed(case)
    result = await case[0].post(case[1][:-5] + '/fork', json={'at_id': rows[1]['question_id'], 'edit': True})
    assert result.status_code == 201
    fork = result.json()
    branch = (case[0], f"/api/conversations/{fork['id']}/runs")
    await send(branch, '新问题', fork['head_id'])
    edited = await history(branch)
    assert edited[-1]['input']['parent_id'] == edited[0]['head_id'] != rows[0]['head_id']
    assert edited[-1]['input']['text'] == '新问题' and await history(case) == rows


async def test_t10_04(case):
    a = await send(case, '原问题')
    b = await send(case, '原问题', a, regenerate_id=a)
    await send(case, '仅在B', b)
    res = await case[0].post(case[1][:-5] + '/select', json={'version_id': a})
    assert res.status_code == 200
    await send(case, '切回A', a)
    assert [m['content'] for m in case[2].calls[-1]] == ['原问题', '你好', '切回A']


async def test_return_to_previous_version(case):
    a = await send(case, '提问')
    b = await send(case, '提问', a, regenerate_id=a)
    c = await send(case, 'B 的追问', b)
    url = case[1][:-5] + '/select'
    await case[0].post(url, json={'version_id': a})
    assert len(await history(case)) == 1
    await case[0].post(url, json={'version_id': b})
    assert (await history(case))[-1]['head_id'] == c


async def test_remove_after_failed_child(case):
    a = await send(case, '需要删除')
    case[2].error = TimeoutError()
    failed = frames(await case[0].post(case[1], json=body(text='未完成追问', parent_id=a)))
    assert failed[-1]['type'] == 'run.failed'
    first = (await history(case))[0]
    url = case[1][:-5] + '/remove-path'
    preview = await case[0].post(url, json={'at_id': a})
    assert preview.status_code == 200 and preview.json()['affected_ids'] == [first['question_id'], a]
    removed = await case[0].post(url, json={'at_id': a, 'expected': preview.json()['affected_ids']})
    assert removed.is_success and not await history(case)
    assert (await case[0].get('/api/runs/' + failed[0]['run_id'])).status_code == 404


async def test_deleted_request_never_regenerates(case):
    client, url, model, app, _ = case
    original = body(text='这段文字必须删除')
    events = frames(await client.post(url, json=original))
    first = (await history(case))[0]
    affected = [first['question_id'], first['head_id']]
    result = await client.post(url[:-5] + '/remove-path', json={'at_id': affected[1], 'expected': affected})
    assert result.is_success
    replay = await client.post(url, json=original)
    assert replay.status_code == 409 and len(model.calls) == 1
    assert (await client.get('/api/runs/' + events[0]['run_id'])).status_code == 404
    async with app.state.sessions() as db:
        marker = await db.get(Run, events[0]['run_id'])
        assert marker.body == {} and marker.status == 'removed'


async def test_t10_05(case):
    rows = await seed(case)
    url = case[1][:-5] + '/remove-path'
    data = {'at_id': rows[1]['question_id']}
    preview = await case[0].post(url, json=data)
    assert preview.json()['affected_ids'] == [t[k] for t in rows[1:] for k in ('question_id', 'head_id')]
    assert (await case[0].post(url, json={**data, 'expected': [rows[2]['head_id']]})).status_code == 409
    assert await history(case) == rows


async def test_t10_06(case):
    a = await send(case, '问')
    b = await send(case, '问', a, regenerate_id=a)
    c = await send(case, '后继', b)
    rows = await history(case)
    affected = [b, rows[1]['question_id'], c]
    res = await case[0].post(case[1][:-5] + '/remove-path', json={'at_id': b, 'expected': affected})
    assert res.json()['removed_ids'] == affected
    assert (await history(case))[0]['versions'] == [a]
    assert (await case[0].get('/api/runs/' + rows[0]['id'])).status_code == 404


async def test_t10_07(case, credentials):
    client, url = case[:2]
    base = url[:-5]
    await send(case, '甲独有')
    run = (await history(case))[0]['id']
    assert (await client.get(base)).status_code == 200
    assert (await client.post(base + '/trash')).status_code == 200
    assert (await client.get(base)).status_code == (await client.get('/api/runs/' + run)).status_code == 404
    assert (await client.post(base + '/restore')).status_code == 200
    assert (await client.get(base)).status_code == 200
    await client.post(base + '/trash')
    await login(client, {**credentials, 'username': '乙' + credentials['username']})
    assert (await client.post(base + '/restore')).status_code == 404


async def test_expired_restore(case):
    from app.chat.trash import utcnow
    client, url, _, app, _ = case
    chat = url.split('/')[3]
    async with app.state.sessions.begin() as db:
        (await db.get(Conversation, chat)).deleted_at = utcnow() - timedelta(days=31)
    assert (await client.post(url[:-5] + '/restore')).status_code == 404


async def test_t10_08(case):
    from app.chat.trash import purge_due
    client, url, _, app, owner = case
    head = await send(case, '保留副本')
    branch = (await client.post(url[:-5] + '/fork', json={'at_id': head})).json()['id']
    await client.post(url[:-5] + '/trash')
    async with app.state.sessions() as db:
        chat_id = url.split('/')[3]
        deleted = (await db.get(Conversation, chat_id)).deleted_at
        assert await purge_due(db, deleted + timedelta(days=29), owner) == 0
        assert await purge_due(db, deleted + timedelta(days=30), owner) == 1
        assert await db.scalar(select(Run.id).where(Run.chat_id == chat_id)) is None
    assert (await history(case, branch))[0]['input']['text'] == '保留副本'
