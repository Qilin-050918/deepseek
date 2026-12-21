import asyncio
import pytest

from test_roles import Planner, ask, data, job
from test_single import scenario
from test_runs import case, frames, body
from test_index import library, add, URL

pytestmark = pytest.mark.asyncio


def setup(*jobs):
    from app.agents.roles import Task
    ctx,_=scenario(Planner())
    ctx.chat.mode='multi'
    return ctx,[Task.model_validate(j) for j in jobs]


@pytest.mark.parametrize('jobs',[
    [job('chat'),job('chat')],
    [job('code','a',['b']),job('chat','b',['a']),job('search')],
    [job('chat'),job('code','c',['missing'])]])
async def test_t26_01(jobs,monkeypatch):
    from app.agents import schedule
    ctx,tasks=setup(*jobs)
    async def forbidden(*args):
        pytest.fail('非法计划不能启动任何一个子任务')
    monkeypatch.setattr(schedule,'run_task',forbidden)
    with pytest.raises(ValueError):
        await schedule.execute(ctx,tasks)


async def test_t26_02_03_04_05(monkeypatch):
    from app.agents import schedule
    from app.agents.roles import TaskResult
    ctx,tasks=setup(job('document','docs'),job('search'),job('code'),job('image'),
                    job('chat','summary',['docs','search']))
    active=set()
    started={t.id:asyncio.Event() for t in tasks}
    gates={t.id:asyncio.Event() for t in tasks}
    order=[]
    async def controlled(ctx,task,deps):
        active.add(task.id)
        order.append(('start',task.id,len(active),'image' in active))
        started[task.id].set()
        await gates[task.id].wait()
        active.remove(task.id)
        order.append(('end',task.id,0,False))
        return TaskResult(task.id,'completed',task.id,[])
    monkeypatch.setattr(schedule,'run_task',controlled)
    running=asyncio.create_task(schedule.execute(ctx,tasks))
    try:
        async with asyncio.timeout(4):
            await started['docs'].wait(); await started['search'].wait()
            assert not started['code'].is_set() and not started['summary'].is_set()
            gates['search'].set()
            for key in ('summary','image','code','docs'):
                gates[key].set()
            results=await running
    finally:
        for gate in gates.values(): gate.set()
        await asyncio.gather(running,return_exceptions=True)
    assert max(item[2] for item in order)==2 and all(n==1 for _,_,n,image in order if image)
    timeline=[(k,t) for k,t,_,_ in order]
    assert timeline.index(('start','summary'))>max(timeline.index(('end',k)) for k in ('docs','search'))
    assert list(results)==[t.id for t in tasks] and all(k==r.text for k,r in results.items())


async def test_t26_06(case):
    from test_uploads import finished, upload
    item=await finished(case,await upload(case))
    async def failed(query): raise TimeoutError('不应暴露异常内容')
    case[3].state.search=failed
    model=Planner(job('search',instruction='Python'),job('document','docs'),job('chat','summary',['search']),
                  answer='保留文档[资料 1]')
    events=await ask(case,model,attachment_ids=[item['id']])
    assert events[-1]['type']=='run.completed'
    failed={d.get('task_id'):d for d in data(events,'node.failed')}
    assert failed['summary']['skipped'] and '未核实' in failed['search']['message']
    assert '不应暴露异常内容' not in repr(events)
    assert '已分析' in str(model.calls[-1]) and data(events,'citation')[0]['task_id']=='docs'
    assert '搜索' in ''.join(d['text'] for d in data(events,'answer.delta'))


async def test_t26_07(case):
    queries=[]
    async def search(query):
        queries.append(query)
        return [{'title':'文档','url':'https://example.org/a','content':'有用信息'}]
    case[3].state.search=search
    model=Planner(*[job('search',f's{i}',instruction='Python') for i in range(7)],
                  *[job('chat',f'c{i}') for i in range(5)])
    events=await ask(case,model)
    assert len(queries)==6 and len(model.calls)<=12
    assert '上限' in str(data(events,'answer.delta')) and '已分析' in str(data(events,'answer.delta'))
    assert events[-1]['type']=='run.completed'
    last=data(events,'node.completed')[-1]
    assert last['tools_used']==6 and last['generations_used']==len(model.calls)


async def test_t26_08(monkeypatch):
    from app.agents import schedule
    ctx,tasks=setup(job('chat','a'),job('code','b'),job('search','c'))
    started=[]
    closed=[]
    ready=asyncio.Event()
    async def wait(ctx,task,deps):
        started.append(task.id)
        if len(started)==2: ready.set()
        try: await asyncio.Event().wait()
        finally: closed.append(task.id)
    monkeypatch.setattr(schedule,'run_task',wait)
    pending=asyncio.create_task(schedule.execute(ctx,tasks))
    await asyncio.wait_for(ready.wait(),3)
    ctx.cancelled.set()
    await asyncio.wait_for(pending,3)
    assert sorted(closed)==sorted(started)==['a','b']


async def test_revoked_result_not_sent_to_summary(case):
    kb=await library(case)
    doc=await add(case,kb,b'ORANGE-72 CONFIDENTIAL')
    class Revoke(Planner):
        async def generate(self,route,messages,**kwargs):
            async for chunk in super().generate(route,messages,**kwargs):
                yield chunk
            if len(self.calls)==2:
                response=await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/delete",json={'confirmed':True})
                assert response.is_success
    model=Revoke(job('rag','docs',instruction='ORANGE-72'),job('chat','dependent',['docs']))
    events=await ask(case,model,kb_id=kb)
    assert len(model.calls)==2 and not data(events,'citation')
    assert events[-1]['type']=='run.failed' and '失效' in events[-1]['data']['message']
    assert not data(events,'answer.delta')


async def test_real_cancel_stops_both_subgraphs(case):
    from test_roles import new
    ready=asyncio.Event()
    started=[]
    closed=[]
    class Waiting(Planner):
        async def generate(self,route,messages,**kwargs):
            if '专项任务' not in messages[0]['content']:
                async for chunk in super().generate(route,messages,**kwargs): yield chunk
                return
            started.append(1)
            if len(started)==2: ready.set()
            try: await asyncio.Event().wait()
            finally: closed.append(1)
    case[3].state.provider=Waiting(job('chat','a'),job('chat','b'),job('chat','c'))
    client=case[0]
    path=await new(case)+'/runs'
    payload=body(text='设计方案')
    pending=asyncio.create_task(client.post(path,json=payload))
    try:
        await asyncio.wait_for(ready.wait(),5)
        run=(await client.get(path+'/by-request/'+payload['request_id'])).json()
        await client.post('/api/runs/'+run['id']+'/cancel')
        events=frames(await asyncio.wait_for(pending,4))
        assert len(started)==len(closed)==2
        assert [e['type'] for e in events if e['type'].startswith('run.')]==['run.started','run.cancelled']
    finally:
        pending.cancel()
        await asyncio.gather(pending,return_exceptions=True)


async def test_reverse_completion_keeps_each_web_reference(case):
    second_done=asyncio.Event()
    order=[]
    async def search(query):
        if query=='Python':
            await asyncio.wait_for(second_done.wait(),3)
        return [dict(title=query,url=f'https://example.org/{query}',content=query+' result')]
    class Reverse(Planner):
        async def generate(self,route,messages,**options):
            policy=messages[0]['content']
            if '专项任务' in policy:
                name='Python' if 'Python result' in str(messages) else 'Java'
                order.append(name)
                yield ModelChunk(text=name+'[网页 1]')
                if name=='Java':
                    second_done.set()
                return
            async for chunk in super().generate(route,messages,**options):
                yield chunk
    from app.providers.types import ModelChunk
    case[3].state.search=search
    model=Reverse(job('search','first',instruction='Python'),job('search','second',instruction='Java'),
                  answer='Java[网页 2]，Python[网页 1]')
    events=await ask(case,model,text='查 Python 和 Java 的最新文档')
    assert order==['Java','Python']
    assert 'Java[网页 2]' in str(model.calls[-1]) and 'Python[网页 1]' in str(model.calls[-1])
    assert [(c['id'], c['task_id'], c['title']) for c in data(events,'citation')]==[
        (2,'second','Java'),(1,'first','Python')]


async def test_revoke_does_not_discard_unrelated_web_result(case):
    from app.providers.types import ModelChunk
    kb=await library(case)
    doc=await add(case,kb,b'ORANGE-72 REVOKE_ME')
    async def search(query):
        return [{'title':'公开文档','url':'https://example.org/a','content':'WEB_CONTENT'}]
    case[3].state.search=search
    web_done=asyncio.Event()
    class Changed(Planner):
        async def generate(self,route,messages,**kwargs):
            if 'REVOKE_ME' in str(messages) and '专项任务' in messages[0]['content']:
                self.calls.append(messages)
                await asyncio.wait_for(web_done.wait(),3)
                yield ModelChunk(text='REVOKE_ME')
                await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/delete",json={'confirmed':True})
                return
            async for chunk in super().generate(route,messages,**kwargs):yield chunk
            if 'WEB_CONTENT' in str(messages): web_done.set()
    model=Changed(job('rag','docs',instruction='ORANGE-72'),job('search','web',instruction='Python'),
                  job('chat','dependent',['docs']),answer='网页结论[网页 1]')
    events=await ask(case,model,kb_id=kb)
    assert events[-1]['type']=='run.completed' and '失效' in repr(events)
    assert 'REVOKE_ME' not in repr(model.calls[-1]) and 'REVOKE_ME' not in repr(events)
    assert [d['task_id'] for d in data(events,'citation')]==['web']
    assert any(d.get('task_id')=='dependent' and d.get('skipped') for d in data(events,'node.failed'))
