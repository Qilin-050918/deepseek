"""模型能力与适配器离线测试。禁止向供应商发送测试数据。"""

from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio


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
