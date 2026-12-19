"""模型能力与适配器离线测试。禁止向供应商发送测试数据。"""

from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr

from app.providers.catalog import Catalog
from app.providers.types import ModelSpec


@pytest.fixture
def catalog():
    return Catalog([
        ModelSpec(alias='light', label='轻量', model_id='private/light', verified=True),
        ModelSpec(alias='pro', label='专业', model_id='private/pro', verified=True),
    ], configured=True)


@pytest.mark.asyncio
async def test_t05_02(app, signed_client, catalog):
    app.state.catalog = catalog
    app.state.settings.siliconflow_api_key = SecretStr('not-a-real-secret')
    response = await signed_client.get('/api/models')
    assert [m['alias'] for m in response.json()['models'] if m['enabled']] == ['light', 'pro']
    assert 'private/' not in response.text and 'not-a-real-secret' not in response.text
    assert catalog.resolve('light', 'auto', False).answer == 'private/light'
    assert catalog.resolve('pro', 'auto', False).answer == 'private/pro'


def test_t05_02_fail_closed(catalog):
    with pytest.raises(ValueError, match='未知'):
        catalog.resolve('unknown', 'auto', False)
    candidate = ModelSpec(alias='candidate', label='待核验', model_id='private/id')
    with pytest.raises(ValueError, match='未核验'):
        Catalog([candidate], configured=True).resolve('candidate', 'auto', False)
    with pytest.raises(ValueError, match='密钥'):
        Catalog([candidate], configured=False).resolve('candidate', 'auto', False)
    with pytest.raises(ValueError, match='重复'):
        Catalog([candidate, candidate], configured=True)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    transport = AsyncMock(side_effect=AssertionError('离线用例不得访问外部服务'))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', transport)
    yield
    transport.assert_not_called()


@pytest_asyncio.fixture
async def signed_client(client, credentials):
    assert (await client.post('/api/auth/register', json=credentials)).status_code == 201
    assert (await client.post('/api/auth/login', json=credentials)).status_code == 200
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    return client


@pytest.mark.asyncio
async def test_t05_01(signed_client):
    response = await signed_client.get('/api/models')
    assert response.status_code == 200
    models = response.json()['models']
    assert models and not any(model['enabled'] for model in models)
    assert all('密钥' in model['reason'] for model in models)


@pytest.mark.asyncio
async def test_t05_01_requires_login(client):
    assert (await client.get('/api/models')).status_code == 401


@pytest.fixture
def budget_model():
    return ModelSpec(alias='budget', label='分档', model_id='private/budget', verified=True,
                     thinking='budget', budgets={'low': 1024, 'medium': 4096, 'high': 8192})


@pytest.mark.parametrize('effort, expected', [
    ('off', {'enable_thinking': False}),
    ('low', {'enable_thinking': True, 'thinking_budget': 1024}),
    ('medium', {'enable_thinking': True, 'thinking_budget': 4096}),
    ('high', {'enable_thinking': True, 'thinking_budget': 8192}),
])
def test_t05_03(budget_model, effort, expected):
    catalog = Catalog([budget_model], configured=True)
    assert catalog.resolve('budget', effort, False).params == expected
    assert catalog.public_models()[0].efforts == ('auto', 'off', 'low', 'medium', 'high')


@pytest.mark.asyncio
async def test_t05_03_adapter(budget_model, monkeypatch):
    from langchain_core.messages import AIMessageChunk
    from app.providers import siliconflow

    calls = []
    class LocalModel:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        async def astream(self, messages):
            assert messages == [{'role': 'user', 'content': '你好'}]
            yield AIMessageChunk(content='', additional_kwargs={'reasoning_content': '不展示'})
            yield AIMessageChunk(content='你好', usage_metadata={'input_tokens': 2, 'output_tokens': 1, 'total_tokens': 3})

    monkeypatch.setattr(siliconflow, 'ChatOpenAI', LocalModel)
    catalog = Catalog([budget_model], configured=True)
    route = catalog.resolve('budget', 'low', False)
    messages = [{'role': 'user', 'content': '你好'}]
    provider = siliconflow.SiliconFlow(SecretStr('test-token'), catalog)
    for adapter, consent in [(provider, False), (siliconflow.SiliconFlow(None, catalog), True)]:
        with pytest.raises(PermissionError):
            async for _ in adapter.generate(route, messages, confirmed=consent):
                pytest.fail('未授权或未配置时不应输出')
    assert not calls
    chunks = [chunk async for chunk in provider.generate(route, messages, confirmed=True)]
    assert len(calls) == 1 and calls[0]['model'] == 'private/budget'
    assert calls[0]['base_url'] == 'https://api.siliconflow.cn/v1'
    assert calls[0]['extra_body'] == {'enable_thinking': True, 'thinking_budget': 1024}
    assert len(chunks) == 1 and chunks[0].text == '你好' and chunks[0].usage['total_tokens'] == 3
    assert '不展示' not in repr(chunks)


@pytest.mark.parametrize('text, expected', [
    ('你好！', 'off'), ('介绍一下 Python', 'low'), ('比较两种方案的优缺点', 'medium'),
    ('请分步骤推导并验证这个结论', 'high'),
])
def test_t05_04(budget_model, text, expected):
    catalog = Catalog([budget_model], configured=True)
    route = catalog.resolve('budget', 'auto', False, text=text)
    assert route.effort == expected
    assert route.params == catalog.resolve('budget', expected, False).params


def test_t05_04_limits():
    limited = ModelSpec(alias='limited', label='部分档位', model_id='private/id', verified=True,
                        thinking='budget', budgets={'low': 1024, 'medium': 2048})
    binary = ModelSpec(alias='binary', label='二态', model_id='private/bin', verified=True, thinking='binary')
    catalog = Catalog([limited, binary], configured=True)
    assert catalog.resolve('limited', 'auto', False, text='分步推导并验证').effort == 'medium'
    assert catalog.resolve('binary', 'auto', False, text='你好').effort == 'off'
    assert catalog.resolve('binary', 'auto', False, text='分步推导并验证').effort == 'on'
    assert catalog.resolve('limited', 'off', False, text='分步推导').effort == 'off'


@pytest.mark.asyncio
async def test_t05_05(app, signed_client):
    binary = ModelSpec(alias='binary', label='二态', model_id='private/bin', verified=True, thinking='binary')
    app.state.catalog = Catalog([binary], configured=True)
    models = (await signed_client.get('/api/models')).json()['models']
    assert models[0]['efforts'] == ['auto', 'off', 'on']
    path = '/api/models/resolve'
    rejected = await signed_client.post(path, json={'alias': 'binary', 'effort': 'high'})
    assert rejected.status_code == 422 and '思考强度' in rejected.json()['message']
    accepted = await signed_client.post(path, json={'alias': 'binary', 'effort': 'on'})
    assert accepted.status_code == 200
    assert accepted.json() == {'router': 'binary', 'answer': 'binary', 'effort': 'on'}
    assert app.state.catalog.resolve('binary', 'on', False).params == {'enable_thinking': True}
    assert (await signed_client.post(path, json={'alias': 'unknown'})).status_code == 422
    assert (await signed_client.post(path, json={'alias': 'binary', 'params': {}})).status_code == 422


@pytest.mark.asyncio
async def test_t05_06(app, signed_client, budget_model):
    tool = ModelSpec(alias='tool', label='工具', model_id='private/tool', verified=True, tools=True)
    unverified = ModelSpec(alias='other', label='未核验', model_id='private/other', tools=True)
    catalog = Catalog([budget_model, unverified, tool], configured=True)
    app.state.catalog = catalog
    route = catalog.resolve('budget', 'medium', True)
    assert route.router == 'private/tool' and route.answer == 'private/budget'
    assert route.params['thinking_budget'] == 4096 and route.router_params == {}
    response = await signed_client.post('/api/models/resolve', json={
        'alias': 'budget', 'effort': 'auto', 'text': '分步推导', 'needs_tools': True,
    })
    assert response.json() == {'answer': 'budget', 'router': 'tool', 'effort': 'high'}
    assert 'private/' not in response.text
    assert catalog.resolve('budget', 'off', False).router == 'private/budget'
    assert catalog.resolve('tool', 'auto', True).router == 'private/tool'


def test_t05_06_no_compatible_router(budget_model):
    with pytest.raises(ValueError, match='工具'):
        Catalog([budget_model], configured=True).resolve('budget', 'auto', True)


def test_t05_06_thinking_conflict(budget_model):
    exclusive = budget_model.model_copy(update={'tools': True})
    tool = ModelSpec(alias='tool', label='工具', model_id='private/tool', verified=True, tools=True)
    catalog = Catalog([exclusive, tool], configured=True)
    assert catalog.resolve('budget', 'high', True).router == 'private/tool'
    assert catalog.resolve('budget', 'off', True).router == 'private/budget'
