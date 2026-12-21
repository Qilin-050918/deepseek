import pytest
from test_branches import history, send
from test_runs import body, case, frames, login
from app.providers.types import ModelChunk, ModelSpec

pytestmark = pytest.mark.asyncio


async def test_t22_02(case):
    client, url, model = case[:3]
    model.error = RuntimeError()
    last = frames(await client.post(url, json=body()))[-1]
    assert last['type'] == 'run.failed'
    model.error = None
    await send(case, '问候', continue_id=last['run_id'])
    assert model.calls[-1][-2] == {'role': 'assistant', 'content': '你'}
    assert (await history(case))[-1]['answer'] == '你你好'
    assert (await client.post(url, json=body(continue_id=last['run_id']))).status_code == 409


async def test_new_question_excludes_partial(case):
    client, url, model = case[:3]
    model.error = RuntimeError()
    await client.post(url, json=body())
    model.error = None
    await send(case, '新问题')
    assert model.calls[-1] == [{'role':'user','content':'新问题'}]


async def test_t22_03(case):
    client, url, model, app, _ = case
    old = await send(case, '问候')
    app.state.catalog.models['other'] = ModelSpec(alias='other', label='乙', model_id='local/b', verified=True)
    async def other(route, messages, **options):
        assert route.answer == 'local/b'
        yield ModelChunk(text='乙答')
    model.generate = other
    new = await send(case, '问候', old, regenerate_id=old, models=['other'])
    assert new != old and (await history(case))[0]['answer'] == '乙答'
    await client.post(url[:-5] + '/select', json={'version_id':old})
    assert (await history(case))[0]['answer'] == '你好'


async def test_t22_04_05(case, credentials):
    client, url = case[:2]
    old = await send(case, '问候')
    endpoint = url[:-5] + '/feedback/' + old
    for vote in ('up', 'down'):
        assert (await client.post(endpoint, json={'reaction':vote})).status_code == 200
    assert (await client.post(endpoint, json={'favorite':True})).json() == {'reaction':'down','favorite':True}
    assert (await history(case))[0]['feedback'] == {'reaction':'down','favorite':True}
    assert not (await client.get('/api/conversations')).json()['items'][0]['favorite']
    await send(case, '问候', old, regenerate_id=old)
    assert not (await history(case))[0]['feedback']['favorite']
    assert (await client.post(endpoint, json={'reaction':None})).json()['reaction'] is None
    await login(client, dict(credentials, username='乙'+credentials['username']))
    assert (await client.post(endpoint, json={'favorite':True})).status_code == 404


@pytest.mark.parametrize('temporary',[False,True])
async def test_empty_continuation_does_not_commit_partial(case,temporary):
    client,url,model=case[:3]
    if temporary:
        chat=(await client.post('/api/conversations',json={'temporary':True})).json()['id']
        url=f'/api/conversations/{chat}/runs'
    model.error=RuntimeError()
    original=frames(await client.post(url,json=body()))[-1]
    async def no_text(*args,**kwargs):
        yield ModelChunk(text=' ',usage={'total_tokens':1})
    model.generate=no_text
    events=frames(await client.post(url,json=body(continue_id=original['run_id'])))
    assert events[-1]['type']=='run.failed'
    saved=(await client.get('/api/runs/'+events[0]['run_id'])).json()
    assert saved['head_id'] is None and saved['answer'].strip()=='你'
