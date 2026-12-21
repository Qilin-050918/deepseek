import asyncio
import pytest
from test_runs import body, case, frames, login
from test_branches import history, send
from test_single import request_tool
from app.providers.types import ModelSpec, ModelChunk
from app.memory import context

pytestmark = pytest.mark.asyncio


def pair(**changes):
    return body(**dict({'models':['local','other'], 'compare_confirmed':True}, **changes))


class Pair:
    def __init__(self, case, fail=(), block=False):
        app = case[3]
        for alias in ('local','other'):
            app.state.catalog.models[alias] = ModelSpec(alias=alias, label=alias, model_id='local/'+alias,
                                                       tools=True, verified=True)
        app.state.provider = self
        self.calls, self.offered = [], []
        self.fail, self.block = fail, block
        self.reached = asyncio.Event()
        self.closed = set()

    async def decide(self, route, messages, tools, **kwargs):
        self.offered.append({t.name for t in tools})
        if messages[-1]['content'] == '写操作':
            return request_tool('draw' if route.alias == 'local' else 'save_memory')
        from langchain.messages import AIMessage
        return AIMessage(content='', usage_metadata={'input_tokens':1,'output_tokens':1,'total_tokens':2})

    async def generate(self, route, messages, **kwargs):
        key = route.alias
        self.calls.append((key, messages))
        if len(self.calls) == 2:
            self.reached.set()
        try:
            if self.block:
                await asyncio.Event().wait()
            if key in self.fail:
                raise ValueError('private')
            yield ModelChunk(text=key+'回答', usage={'total_tokens':4})
        finally:
            self.closed.add(key)


async def start(client, url, payload):
    events = frames(await client.post(url, json=payload))
    assert [e['seq'] for e in events] == list(range(1,len(events)+1))
    assert len([e for e in events if e['type'].startswith('run.') and e['type'] != 'run.started']) == 1
    path = '/api/runs/'+events[0]['run_id']
    return path, (await client.get(path)).json(), events


async def test_t23_02(case):
    client,url,model = case[:3]
    for payload in [pair(models=['local']*2),pair(output='image',image_confirmed=True),pair(compare_confirmed=False),pair()]:
        assert (await client.post(url,json=payload)).status_code == 422
    assert not model.calls


@pytest.mark.parametrize('temporary',[False,True])
async def test_t23_03_06(case, monkeypatch, temporary):
    client,url = case[:2]
    model = Pair(case)
    import app.agents.single as single
    keys=[]
    def record(ctx):
        keys.append((context.thread_id(ctx),ctx.budget))
        return keys[-1][0]
    monkeypatch.setattr(single, 'thread_id',record)
    if temporary:
        chat = (await client.post('/api/conversations',json={'temporary':True})).json()['id']
        url = f'/api/conversations/{chat}/runs'
    payload=pair()
    path, saved, events = await start(client,url,payload)
    assert len(keys)==2 and keys[0][0]!=keys[1][0] and keys[0][1] is not keys[1][1]
    assert model.calls[0][1]==model.calls[1][1]
    assert (await client.post(url,json=payload)).json()['candidates']==saved['candidates'] and len(model.calls)==2
    assert (await client.post(url,json=body())).status_code==409
    if not temporary:
        assert (await history(case))[-1]['candidates']==saved['candidates']
    a,b=saved['candidates']
    assert b['answer']=='other回答' and b['usage']['total_tokens']==6 and b['elapsed_ms']>=0
    adopt=path+'/adopt/'
    result=(await client.post(adopt+b['id'])).json()
    assert result['head_id'] and result['answer']=='other回答'
    assert (await client.post(adopt+a['id'])).status_code==409
    assert (await client.post(adopt+b['id'])).json()['head_id']==result['head_id']
    frames(await client.post(url,json=body(text='追问',parent_id=result['head_id'])))
    assert [m['content'] for m in model.calls[-1][1]]==['问候','other回答','追问']
    if not temporary:
        first=(await history(case))[0]
        assert first['versions']==[result['head_id']] and first['answer']=='other回答'


async def test_t23_04(case,credentials):
    client,url=case[:2]
    Pair(case,['local'])
    path,saved,events=await start(client,url,pair())
    assert events[-1]['type']=='run.completed' and 'private' not in str(saved)
    a,b=saved['candidates']
    assert [a['status'],b['status']]==['failed','completed']
    assert (await client.post(path+'/adopt/'+a['id'])).status_code==409
    await login(client,dict(credentials,username='乙'+credentials['username']))
    assert (await client.post(path+'/adopt/'+b['id'])).status_code==404


async def test_t23_07(case):
    model=Pair(case)
    _,saved,events=await start(*case[:2],pair(text='写操作'))
    assert model.offered==[{'search_public'}]*2 and not model.calls
    assert sum(e['type']=='tool.failed' for e in events)==2
    assert not any(e['type'].startswith('image') for e in events)


async def test_t23_08(case):
    client,url=case[:2]
    model=Pair(case,block=True)
    payload=pair()
    task=asyncio.create_task(client.post(url,json=payload))
    await asyncio.wait({task, wait:=asyncio.create_task(model.reached.wait())},timeout=6,return_when=asyncio.FIRST_COMPLETED)
    if task.done():
        wait.cancel()
        frames(task.result())
    assert model.reached.is_set()
    saved=(await client.post(url,json=payload)).json()
    result=await client.post('/api/runs/'+saved['id']+'/cancel')
    assert all(c['status']=='cancelled' for c in result.json()['candidates'])
    events=frames(await asyncio.wait_for(task,5))
    assert [e['type'] for e in events if e['type'].startswith('run.')] == ['run.started','run.cancelled']
    assert model.closed=={'local','other'}


async def test_t23_09(case):
    model=Pair(case,['local','other'])
    path,saved,events=await start(*case[:2],pair())
    assert saved['status']=='failed' and len(model.calls)==2
    for c in saved['candidates']:
        assert c['status']=='failed'
        assert (await case[0].post(path+'/adopt/'+c['id'])).status_code==409


@pytest.mark.parametrize('mode',['stop','disconnect','restart','temporary'])
async def test_finished_side_survives_stop(case,mode):
    from app.runs import stream
    client,url,_,app,_=case
    if mode=='temporary':
        chat=(await client.post('/api/conversations',json={'temporary':True})).json()['id']
        url=f'/api/conversations/{chat}/runs'
    model=Pair(case)
    release=asyncio.Event()
    async def uneven(route,messages,**options):
        if route.alias=='other':
            await release.wait()
        yield ModelChunk(text=route.alias)
    model.generate=uneven
    payload=pair()
    task=asyncio.create_task(client.post(url,json=payload))
    try:
        async with asyncio.timeout(6):
            while True:
                result=await client.get(url+'/by-request/'+payload['request_id'])
                if result.status_code==200 and result.json()['candidates'][0]['status']=='completed':
                    break
                await asyncio.sleep(.02)
        run=result.json()['id']
        path='/api/runs/'+run
        if mode=='restart':
            await stream.record(app.state.sessions,run,'run.failed',{'status':'interrupted'})
            app.state.stops[run].set()
        elif mode=='disconnect':
            app.state.stops[run].set()
        else:
            await client.post(path+'/cancel')
        events=frames(await asyncio.wait_for(task,5))
        assert [e['type'] for e in events if e['type'].startswith('run.')]==['run.started','run.completed']
        saved=(await client.get(path)).json()
        a,b=saved['candidates']
        assert a['status']=='completed' and b['status']==('interrupted' if mode=='restart' else 'cancelled')
        assert (await client.post(path+'/adopt/'+a['id'])).json()['answer']=='local'
    finally:
        release.set()
        await asyncio.gather(task,return_exceptions=True)
