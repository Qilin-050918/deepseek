import asyncio

import pytest
from sqlalchemy import select

from app.kb.models import Document, Retired
from app.providers.catalog import Catalog
from app.providers.types import ModelChunk, ModelSpec
from test_context import temporary
from test_extract import lecture
from test_index import library, add, URL
from test_runs import body, case, frames, login
from test_single import ScriptedModel, request_tool
from test_uploads import finished, upload

pytestmark = pytest.mark.asyncio


class Reader(ScriptedModel):
    async def generate(self, route, messages, *, confirmed):
        self.final = messages
        yield ModelChunk(text='参考 [资')
        yield ModelChunk(text='料 1] [资料 99]')


async def ask(case, key=None, query='ORANGE-72', url=None, parent=None):
    client, path, _, app, _ = case
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
        tools=True, verified=True)], configured=True)
    model = app.state.provider = Reader(*([request_tool('search_knowledge', query=query)] if key else []))
    response = await client.post(url or path, json=body(text=query, kb_id=key, parent_id=parent))
    events = frames(response)
    assert events[-1]['type'] == 'run.completed', events[-1]
    return model, events


def citations(events):
    return [e['data'] for e in events if e['type'] == 'citation']


async def test_t17_01(case, monkeypatch):
    kb = await library(case)
    await add(case, kb)
    def forbidden(*args):
        pytest.fail('未绑定时不得检索')
    monkeypatch.setattr(case[3].state.knowledge, 'collection', forbidden)
    model, events = await ask(case)
    assert 'search_knowledge' not in model.offered[0] and not citations(events)
    assert not any('资料 99' in str(e['data']) for e in events)


async def test_t17_02(case):
    kb = await library(case)
    await add(case, kb, b'\n'.join(f'ORANGE-72 {i}'.encode() for i in range(10)))
    case[3].state.knowledge.rerank = lambda query, hits: sorted(hits, key=lambda h:h.text, reverse=True)
    model, events = await ask(case, kb)
    text = model.inputs[1][-1]['content']
    assert [i for i in range(10) if f'ORANGE-72 {i}' in text] == [5,6,7,8,9]
    assert text.index('ORANGE-72 9') < text.index('ORANGE-72 8')
    assert citations(events)[0]['locator'] == '第 10 行'
    assert '资料 99' not in repr(events)


async def test_t17_03(case, credentials):
    a, b = await library(case), await library(case, '另一个库')
    await add(case, a, b'ORANGE-72 PRIVATE-A')
    await add(case, b, b'ORANGE-72 PRIVATE-B')
    model, _ = await ask(case, b)
    assert 'PRIVATE-B' in repr(model.final) and 'PRIVATE-A' not in repr(model.final)
    await login(case[0], {**credentials, 'username': '乙' + credentials['username']})
    own = await library(case)
    await add(case, own, b'ORANGE-72 PRIVATE-C')
    chat = (await case[0].post('/api/conversations', json={})).json()['id']
    path = f'/api/conversations/{chat}/runs'
    assert (await case[0].post(path, json=body(kb_id=a))).status_code == 404
    model, _ = await ask(case, own, url=path)
    assert 'PRIVATE-C' in repr(model.final) and 'PRIVATE-A' not in repr(model.final)


async def test_t17_04(case):
    kb = await library(case)
    await add(case, kb)
    _, events = await ask(case, kb, '火星环形山')
    assert not citations(events)
    assert '未找到' in ''.join(e['data']['text'] for e in events if e['type'] == 'answer.delta')


async def test_t17_05(case, monkeypatch):
    kb = await library(case)
    doc = await add(case, kb, b'ORANGE-72 REVOKED')
    await add(case, kb, b'ORANGE-72 CURRENT')
    state = case[3].state
    with monkeypatch.context() as m:
        def offline(*args):
            raise RuntimeError('向量服务离线')
        m.setattr(state.knowledge, 'collection', offline)
        result = await case[0].post(f"{URL}/{kb}/documents/{doc['id']}/delete", json={'confirmed':True})
        assert result.is_success
    assert state.knowledge.collection(state.knowledge.model).count() == 2
    model, events = await ask(case, kb)
    assert 'REVOKED' not in repr(model.inputs) and 'CURRENT' in repr(model.final)
    assert citations(events)[0]['file_id'] != doc['file_id']
    await state.knowledge.cleanup()
    assert state.knowledge.collection(state.knowledge.model).count() == 1


async def test_revoke_during_decision(case, monkeypatch):
    key = await library(case)
    doc = await add(case, key, b'ORANGE-72 SECRET')
    original = Reader.decide
    async def revoke(self, *args, **kwargs):
        result = await original(self, *args, **kwargs)
        if len(self.inputs) == 2:
            response = await case[0].post(f"{URL}/{key}/documents/{doc['id']}/delete", json={'confirmed':True})
            assert response.is_success
        return result
    monkeypatch.setattr(Reader, 'decide', revoke)
    model, events = await ask(case, key)
    assert len(model.inputs) == 2 and not hasattr(model, 'final') and not citations(events)
    assert '失效' in repr(events)


def miss_approximate_search(index, monkeypatch):
    # 仅模拟近似索引漏召回；精确读取、距离计算和权限校验均走真实路径。
    collection = index.collection(index.model)
    monkeypatch.setattr(index, 'collection', lambda model: collection)
    monkeypatch.setattr(collection, 'query', lambda **kwargs: {
        'ids': [[]], 'documents': [[]], 'metadatas': [[]], 'distances': [[]]})


@pytest.mark.parametrize(('prefix', 'locator'), [(b'', '第 2 行'), (b'UNRELATED\n' * 80, '第 82 行')],
                         ids=['first_page', 'later_page'])
async def test_empty_approximate_search_preserves_relevance(case, monkeypatch, prefix, locator):
    kb = await library(case)
    await add(case, kb, prefix + b'ORANGE-72 SECOND\nORANGE-72\nUNRELATED')
    miss_approximate_search(case[3].state.knowledge, monkeypatch)
    model, events = await ask(case, kb)
    assert citations(events) and citations(events)[0]['locator'] == locator
    assert 'SECOND' in repr(model.final) and 'UNRELATED' not in repr(model.final)


async def test_delete_during_fallback_preserves_other_document(case, monkeypatch):
    kb = await library(case)
    removed = await add(case, kb, b'ORANGE-72\n' * 40)
    kept = await add(case, kb, b'ORANGE-72 STILL_VALID')
    index = case[3].state.knowledge
    miss_approximate_search(index, monkeypatch)
    collection = index.collection(index.model)
    get = collection.get
    loop = asyncio.get_running_loop()
    deleted = []

    def delete_after_first_page(**kwargs):
        page = get(**kwargs)
        if not deleted and page['ids']:
            path = f"{URL}/{kb}/documents/{removed['id']}/delete"
            request = case[0].post(path, json={'confirmed': True})
            deleted.append(asyncio.run_coroutine_threadsafe(request, loop).result(timeout=10).status_code)
        return page

    monkeypatch.setattr(collection, 'get', delete_after_first_page)
    model, events = await ask(case, kb)
    assert deleted == [200] and collection.count() == 1
    assert [hit['file_id'] for hit in citations(events)] == [kept['file_id']]
    assert 'STILL_VALID' in repr(model.final)


@pytest.mark.parametrize('force_miss', [False, True])
async def test_obsolete_vectors_cannot_hide_valid_hit(case, monkeypatch, force_miss):
    kb = await library(case)
    stale = await add(case, kb, b'ORANGE-72\n' * 60)
    current = await add(case, kb, b'ORANGE-72 STILL_VALID')
    async def deferred():
        pass
    monkeypatch.setattr(case[3].state.knowledge, 'cleanup', deferred)
    response = await case[0].post(f"{URL}/{kb}/documents/{stale['id']}/delete", json={'confirmed':True})
    assert response.is_success
    if force_miss:
        miss_approximate_search(case[3].state.knowledge, monkeypatch)
    model, events = await ask(case, kb)
    assert 'STILL_VALID' in repr(getattr(model,'final',None)) and citations(events)[0]['file_id'] == current['file_id']
    assert len(citations(events)) == 1


async def test_t17_06(case):
    kb = await library(case)
    doc = await add(case, kb)
    chat = await temporary(case)
    model, events = await ask(case, kb, url=f'/api/conversations/{chat}/runs')
    assert 'search_knowledge' in model.offered[0] and citations(events)
    async with case[3].state.sessions() as db:
        rows = list(await db.scalars(select(Document).where(Document.kb_id == kb)))
        assert [(r.id, r.version) for r in rows] == [(doc['id'], 1)]
    assert (await case[0].get(case[1][:-5] + '/history')).json()['kb_id'] is None


async def test_t17_07_local_demo(case):
    client = case[0]
    chat = await temporary(case)
    sample = lecture()
    item = await finished(case, await upload(case, '讲义.pdf', sample, chat=chat))
    response = await client.post(f'/api/conversations/{chat}/runs', json=body(attachment_ids=[item['id']]))
    assert frames(response)[-1]['type'] == 'run.completed'
    assert 'ORANGE-72' in repr(case[2].calls) and (await client.get(URL)).json()['items'] == []
    await client.post(f'/api/conversations/{chat}/close')
    kb = await library(case)
    doc = await add(case, kb, sample, '讲义.pdf')
    model, events = await ask(case, kb)
    assert 'Graph routing' in repr(model.final)
    assert citations(events) == [dict(id=1, title='讲义.pdf', locator='第 2 页', file_id=doc['file_id'])]
    assert (await client.get(case[1][:-5] + '/history')).json()['kb_id'] == kb
    assert (await client.post(f"{URL}/{kb}/documents/{doc['id']}/delete", json={'confirmed': True})).is_success
    model, after = await ask(case, parent=events[-1]['data']['head_id'])
    assert not citations(after) and 'Graph routing' not in repr(model.final)
