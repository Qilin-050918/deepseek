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
