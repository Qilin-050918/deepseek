"""使用固定路由响应，真实运行所有子图和事件持久化。"""
import json

import pytest

from app.providers.types import ModelChunk, ModelSpec
from test_images import painter, request
from test_index import library, add
from test_memories import index, remember, PREF
from test_runs import body, case, frames
from test_uploads import upload, finished

pytestmark = pytest.mark.asyncio


def job(role, key=None, deps=(), instruction='整理资料'):
    return dict(id=key or role, role=role, depends_on=list(deps), instruction=instruction)


class Planner:
    def __init__(self, *tasks, answer='综合回答'):
        self.tasks = tasks
        self.answer = answer
        self.calls = []

    async def generate(self, route, messages, *, confirmed):
        assert confirmed
        self.calls.append(messages)
        policy = messages[0]['content']
        if '任务规划' in policy:
            text = json.dumps({'tasks':self.tasks}, ensure_ascii=False)
        elif '专项任务' in policy:
            text = '已分析'
        else:
            text = self.answer
        yield ModelChunk(text=text, usage={'total_tokens':4})


async def new(case, temporary=False):
    result = await case[0].post('/api/conversations',json={'mode':'multi','temporary':temporary})
    assert result.status_code == 201, result.text
    assert result.json()['mode']=='multi'
    return '/api/conversations/'+result.json()['id']


async def ask(case, model, *, text='对比讲义与 Python 最新文档', temporary=False, **changes):
    path=await new(case,temporary)
    case[3].state.provider=model
    events=frames(await case[0].post(path+'/runs',json=body(text=text,**changes)))
    assert [e['seq'] for e in events] == list(range(1,len(events)+1))
    assert sum(e['type'] in ('run.completed','run.failed','run.cancelled') for e in events)==1
    return events


def data(events,kind):
    return [e['data'] for e in events if e['type']==kind]


async def test_t25_01(case):
    client=case[0]
    path=await new(case)
    assert (await client.post(path+'/update',json={'mode':'single'})).status_code==422
    assert (await client.get(path+'/history')).json()['mode']=='multi'
    assert (await client.post('/api/conversations',json={'mode':'unknown'})).status_code==422
    events=frames(await client.post(path+'/runs',json=body(text='你好')))
    at=events[-1]['data']['head_id']
    fork=await client.post(path+'/fork',json={'at_id':at,'mode':'single'})
    assert fork.json()['mode']=='single'
    assert (await client.get(path)).json()['mode']=='multi'


@pytest.mark.parametrize('temporary',[False,True])
async def test_t25_02(case,temporary):
    model=Planner(job('search'))
    events=await ask(case,model,text='你好',temporary=temporary)
    assert events[-1]['type']=='run.completed'
    assert [d['node'] for d in data(events,'node.started')]==['direct']
    assert len(model.calls)==1 and not data(events,'tool.started')


async def test_t25_03(case):
    model=Planner(job('chat',instruction='写一首诗'))
    events=await ask(case,model)
    assert events[-1]['type']=='run.completed' and not data(events,'tool.started')
    assert any(d.get('role')=='chat' for d in data(events,'node.completed'))
    assert '已分析' in str(model.calls[-1]) and '写一首诗' not in str(events)
    assert data(events,'usage')[-1]['total_tokens']==12


async def test_t25_04(case):
    calls=[]
    async def search(q):
        calls.append(q)
        return [{'title':'公开文档','url':'https://example.org/a','content':'SEARCH_BODY'},
                {'title':'无效网址','url':'file:///a','content':'BAD'}]
    case[3].state.search=search
    model=Planner(job('search','web',instruction='Python 最新文档 EXTRA'),answer='参考[网页 1] [网页 8]')
    events=await ask(case,model)
    assert calls==['Python 最新 文档'] and 'SEARCH_BODY' in str(model.calls[1])
    assert data(events,'citation')==[dict(id=1,url='https://example.org/a',title='公开文档',task_id='web')]
    assert not any(word in repr(events) for word in ('EXTRA','SEARCH_BODY','网页 8','BAD'))
    saved=(await case[0].get('/api/runs/'+events[0]['run_id'])).json()
    assert any(e['data'].get('task_id')=='web' for e in saved['trace'])


async def test_t25_05(case):
    a,b=await library(case),await library(case,'另一个库')
    await add(case,a,b'ORANGE-72 forbidden')
    doc=await add(case,b,b'ORANGE-72 selected')
    model=Planner(job('rag',instruction='ORANGE-72'),answer='参考[资料 1]')
    events=await ask(case,model,kb_id=b)
    assert 'selected' in repr(model.calls[1]) and 'forbidden' not in repr(model.calls)
    link,=data(events,'citation')
    assert link['file_id']==doc['file_id'] and link['task_id']=='rag'
    assert 'selected' not in repr(events)


async def test_t25_06(case,painter):
    model=Planner(job('image'))
    events=await ask(case,model,text='设计一个标志')
    assert data(events,'image.confirmation_needed') and not painter.calls
    assert any(d.get('role')=='image' for d in data(events,'node.started'))
    path=await new(case)
    direct=frames(await case[0].post(path+'/runs',json=body(text='画一张蓝色方块')))
    assert data(direct,'image.confirmation_needed') and not painter.calls
    payload=request(parent_id=direct[-1]['data']['head_id'])
    drawn=frames(await case[0].post(path+'/runs',json=payload))
    assert data(drawn,'image') and any(d.get('role')=='image' for d in data(drawn,'node.completed'))
    assert (await case[0].post(path+'/runs',json=payload)).json()['status']=='completed'
    assert len(painter.calls)==1


async def test_t25_07(case,painter,tmp_path):
    marker=tmp_path/'never'
    code=f'open({str(marker)!r}, "w").close()'
    file=await finished(case,await upload(case,'demo.py',code.encode()))
    model=Planner(job('code',instruction='静态分析'))
    events=await ask(case,model,attachment_ids=[file['id']])
    assert code in str(model.calls[1][-1]['content']) and not marker.exists() and not painter.calls
    assert not data(events,'tool.started')
    from app.agents.roles import ROLE_TOOLS
    assert set(ROLE_TOOLS)=={'chat','search','rag','image','document','code'}
    assert 'generate_image' not in ROLE_TOOLS['code']


async def test_t25_08(case):
    files=[await finished(case,await upload(case,x+'.txt',x.encode())) for x in ['READ_A','READ_B','IGNORE_C']]
    model=Planner(job('document','docs'), job('chat','poem'),answer='[资料 1] [资料 2]')
    events=await ask(case,model,attachment_ids=[x['id'] for x in files[:2]])
    assert 'IGNORE_C' not in str(model.calls)
    assert sum('READ_A' in str(m) and 'READ_B' in str(m) for m in model.calls)==1
    assert {d['file_id'] for d in data(events,'citation')}=={x['id'] for x in files[:2]}
    assert all(d['task_id']=='docs' for d in data(events,'citation'))


async def test_t25_09(case):
    model=Planner(job('chat'),job('unknown'))
    events=await ask(case,model)
    assert len(model.calls)==1 and not data(events,'tool.started')
    assert events[-1]['type']=='run.failed' and data(events,'node.failed')
    assert 'unknown' not in repr(events)


async def test_t25_10(case):
    client,path,model=case[:3]
    assert (await client.post(path,json=body(mode='multi'))).status_code==422
    events=frames(await client.post(path,json=body()))
    assert len(model.calls)==1 and not data(events,'node.started')
    assert events[-1]['type']=='run.completed'


async def test_multi_comparison_stays_read_only(case,painter):
    state=case[3].state
    state.catalog.models['b']=ModelSpec(alias='b',label='乙',model_id='local/b',verified=True)
    model=Planner(job('image'),job('chat'))
    events=await ask(case,model,models=['local','b'],compare_confirmed=True)
    assert events[-1]['type']=='run.completed'
    assert not painter.calls and not data(events,'image.confirmation_needed')
    assert len({e['candidate_id'] for e in events if e['data'].get('role')=='chat'})==2


@pytest.mark.parametrize('dual',[False,True])
async def test_incomplete_final_stream_cannot_be_adopted(case,dual):
    class Interrupted(Planner):
        async def generate(self,route,messages,**kwargs):
            if route.alias=='local' and '汇总主管' in messages[0]['content']:
                yield ModelChunk(text='尚未完成的片段')
                raise TimeoutError('不应泄露的底层错误')
            async for part in super().generate(route,messages,**kwargs):
                yield part
    case[3].state.catalog.models['b']=ModelSpec(alias='b',label='乙',model_id='local/b',verified=True)
    options=dict(models=['local','b'],compare_confirmed=True) if dual else {}
    events=await ask(case,Interrupted(job('chat')),**options)
    path='/api/runs/'+events[0]['run_id']
    saved=(await case[0].get(path)).json()
    assert '不应泄露' not in repr(saved)
    if dual:
        a,b=saved['candidates']
        assert a['status']=='failed' and b['status']=='completed'
        assert (await case[0].post(path+'/adopt/'+a['id'])).status_code==409
    else:
        assert saved['answer']=='尚未完成的片段'
        assert saved['status']=='failed' and saved['head_id'] is None


@pytest.mark.parametrize('temporary',[True,False])
async def test_interrupted_direct_reply_keeps_parent(case,temporary):
    class Timeout(Planner):
        async def generate(self,*args,**kwargs):
            yield ModelChunk(text='一部分')
            raise TimeoutError('不能暴露')
    events=await ask(case,Timeout(),temporary=temporary,text='你好')
    assert events[-1]['type']=='run.failed'
    saved=(await case[0].get('/api/runs/'+events[0]['run_id'])).json()
    assert saved['head_id'] is None and saved['answer']=='一部分'


@pytest.mark.parametrize('all_failed',[True,False])
async def test_no_successful_specialists_not_adoptable(case,all_failed):
    class Errors(Planner):
        async def generate(self,route,messages,**kwargs):
            if '专项任务' in messages[0]['content'] and (all_failed or route.alias=='local'):
                raise TimeoutError('不能采用')
            async for chunk in super().generate(route,messages,**kwargs): yield chunk
    case[3].state.catalog.models['b']=ModelSpec(alias='b',label='乙',model_id='local/b',verified=True)
    events=await ask(case,Errors(job('chat')),models=['local','b'],compare_confirmed=True)
    path='/api/runs/'+events[0]['run_id']
    saved=(await case[0].get(path)).json()
    assert saved['status']==('failed' if all_failed else 'completed')
    a,b=saved['candidates']
    assert a['status']=='failed' and b['status']==('failed' if all_failed else 'completed')
    assert (await case[0].post(path+'/adopt/'+a['id'])).status_code==409


@pytest.mark.parametrize('remove',[True,False])
async def test_memory_version_checked_before_delegation_and_summary(case,index,monkeypatch,remove):
    key=await remember(case)
    def offline(*args):
        raise ConnectionError('索引离线')
    monkeypatch.setattr(index,'replace',offline)
    changes=[]
    class Changed(Planner):
        async def generate(self,route,messages,**kwargs):
            if PREF in repr(messages) and not changes:
                self.calls.append(messages)
                yield ModelChunk(text=PREF)
                path='/api/memories/'+key
                res=await case[0].post(path+'/delete' if remove else path,
                    json={'confirmed':True} if remove else {'confirmed':True,'text':'新版本'})
                changes.append(res.json())
                return
            async for chunk in super().generate(route,messages,**kwargs): yield chunk
    model=Changed(dict(job('chat','pref',instruction='学习偏好'),recall=True),job('chat','next',['pref']))
    events=await ask(case,model,text='我的学习偏好是什么？')
    assert changes and changes[0]['pending']
    assert sum(PREF in repr(ms) for ms in model.calls)==1
    assert PREF not in repr(events) and '失效' in repr(events)
    assert len(model.calls)==2


async def test_current_files_exclude_bound_history_and_allow_scoped_tasks(case):
    client,_,_,app,_=case
    path=await new(case)
    files=[await finished(case,await upload(case,name+'.txt',name.encode())) for name in ['HISTORY_C','CURRENT_A','CURRENT_B']]
    app.state.provider=Planner(job('document'))
    first=frames(await client.post(path+'/runs',json=body(attachment_ids=[files[0]['id']])))
    parent=first[-1]['data']['head_id']
    model=app.state.provider=Planner(job('document'),answer='[资料 1] [资料 2]')
    current=[f['id'] for f in files[1:]]
    events=frames(await client.post(path+'/runs',json=body(text='只看本轮两份',attachment_ids=current,parent_id=parent)))
    assert 'HISTORY_C' not in repr(model.calls)
    assert [d['file_id'] for d in data(events,'citation')]==current
    model=app.state.provider=Planner(dict(job('document','one'),files=[2]),answer='[资料 1]')
    scoped=frames(await client.post(path+'/runs',json=body(text='只看第二份',attachment_ids=current,parent_id=events[-1]['data']['head_id'])))
    assert 'CURRENT_B' in repr(model.calls[1]) and 'CURRENT_A' not in repr(model.calls[1])
    assert data(scoped,'citation')[0]['file_id']==current[1]
    fork=(await client.post(path+'/fork',json={'at_id':parent,'mode':'multi'})).json()
    model=app.state.provider=Planner(job('document'))
    frames(await client.post('/api/conversations/'+fork['id']+'/runs',json=body(text='回顾上一份讲义',parent_id=fork['head_id'])))
    assert 'HISTORY_C' in repr(model.calls[1]) and 'CURRENT_A' not in repr(model.calls)


async def test_multi_does_not_use_small_router_window(case):
    catalog=case[3].state.catalog
    catalog.models['tiny']=ModelSpec(alias='tiny',label='工具模型',model_id='local/tiny',tools=True,
                                    verified=True,context_window=200,reserved_tokens=100)
    text='问题很长'*100
    single=frames(await case[0].post(case[1],json=body(text=text)))
    assert single[-1]['type']=='run.failed'
    events=await ask(case,Planner(job('chat')),text=text)
    assert events[-1]['type']=='run.completed'
