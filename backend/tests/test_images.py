import asyncio

import pytest
import pytest_asyncio

from test_context import temporary
from test_runs import body, case, frames, login
from test_vision import picture

pytestmark = pytest.mark.asyncio


class Painter:
    name = 'offline-paint'
    simulated = True
    sizes = ['512x512']

    def __init__(self):
        self.calls = []
        self.error = None
        self.data = picture('blue', size=(512, 512))

    async def draw(self, prompt, size):
        self.calls.append((prompt,size))
        await asyncio.sleep(.05)
        if self.error:
            raise self.error
        return self.data


@pytest_asyncio.fixture
async def painter(case):
    case[3].state.painter = Painter()
    return case[3].state.painter


def request(**kwargs):
    return body(**dict({'output':'image', 'text':'蓝色方块', 'models':['offline-paint'],
                       'image_confirmed':True, 'image_size':'512x512'}, **kwargs))


async def draw(case, url=None):
    events = frames(await case[0].post(url or case[1], json=request()))
    assert events[-1]['type'] == 'run.completed', events[-1]
    result, = [e['data'] for e in events if e['type'] == 'image']
    assert result['simulated'] is True
    return result['image_id']


async def test_t20_01(case, painter):
    events = frames(await case[0].post(case[1], json=body(text='请帮我画一张蓝色方块')))
    assert any(e['type']=='image.confirmation_needed' for e in events)
    assert not painter.calls and not case[2].calls
    for data in [request(image_confirmed=False), request(image_size='1024x1024'), request(output='text')]:
        assert (await case[0].post(case[1], json=data)).status_code == 422
    assert not painter.calls


async def test_t20_02(case, painter):
    client, url = case[:2]
    payload = request()
    responses = await asyncio.gather(*(client.post(url, json=payload) for _ in range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert len(painter.calls) == 1
    replay = (await client.post(url, json=payload)).json()
    event, = [e for e in replay['trace'] if e['type']=='image']
    gallery = (await client.get('/api/images')).json()
    assert len(gallery['items']) == 1 and gallery['items'][0]['id'] == event['data']['image_id']
    assert not case[2].calls
    assert (await client.post(url, json={**payload,'text':'修改后的提示词'})).status_code == 409


async def test_t20_03(case, painter):
    painter.error = TimeoutError()
    payload = request()
    events = frames(await case[0].post(case[1], json=payload))
    assert events[-1]['type'] == 'run.failed' and '超时' in events[-1]['data']['message']
    assert (await case[0].post(case[1], json=payload)).json()['status'] == 'failed'
    assert len(painter.calls) == 1 and (await case[0].get('/api/images')).json()['items'] == []


async def test_t20_04(case, painter, credentials):
    key = await draw(case)
    url = f'/api/images/{key}'
    assert (await case[0].get(url + '/download')).content == (await case[0].get(url + '/preview')).content == painter.data
    await login(case[0], {**credentials, 'username':'乙' + credentials['username']})
    for path in ['/preview','/download']:
        assert (await case[0].get(url + path)).status_code == 404
    assert (await case[0].get('/api/images')).json()['items'] == []


async def test_t20_05(case, painter):
    chat = await temporary(case)
    path = f'/api/conversations/{chat}'
    key = await draw(case, path + '/runs')
    url = f'/api/images/{key}/download'
    assert (await case[0].get(url)).content == painter.data
    assert (await case[0].get('/api/images')).json()['items'] == []
    assert (await case[0].post(path+'/close')).is_success
    assert (await case[0].get(url)).status_code == 404
    assert not list(case[3].state.files.transient.root.glob('*'))


async def test_invalid_result_not_published(case, painter):
    painter.data = b'bad result'
    events = frames(await case[0].post(case[1], json=request()))
    assert events[-1]['type'] == 'run.failed' and not any(e['type']=='image' for e in events)
    assert (await case[0].get('/api/images')).json()['items'] == []


async def test_unverified_service_disabled(case):
    gallery = await case[0].get('/api/images')
    assert gallery.json()['model'] is None
    assert (await case[0].post(case[1], json=request())).status_code == 409


@pytest.mark.parametrize('mode', ['image', 'vision'])
async def test_stop_cancels_local_provider(case, painter, mode):
    from test_uploads import upload, finished
    started, closed, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    async def blocked(*args):
        started.set()
        try:
            await release.wait()
        finally:
            closed.set()
    if mode == 'image':
        painter.draw = blocked
        payload = request()
    else:
        item = await finished(case, await upload(case, 'a.png', picture('red')))
        case[3].state.vision = painter
        painter.describe = blocked
        payload = body(vision_confirmed=True, attachment_ids=[item['id']])
    task = asyncio.create_task(case[0].post(case[1], json=payload))
    try:
        await asyncio.wait_for(started.wait(), 3)
        run_id, = case[3].state.stops.keys()
        assert (await case[0].post(f'/api/runs/{run_id}/cancel')).is_success
        await asyncio.wait_for(closed.wait(), 1)
    finally:
        release.set()
        result = await task
    assert frames(result)[-1]['type'] == 'run.cancelled' and not case[2].calls
