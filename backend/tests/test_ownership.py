"""T04：只从登录态推导所有者，按资源 ID 和所有者一起查询。"""

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.asyncio
PATH = '/api/conversations'


async def sign_in(client, credentials):
    client.cookies.clear()
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    assert (await client.post('/api/auth/register', json=credentials)).status_code == 201
    response = await client.post('/api/auth/login', json=credentials)
    assert response.status_code == 200
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    return response.json()['id']


async def test_t04_04(client, credentials, connection):
    owner = await sign_in(client, credentials)
    created = await client.post(PATH, json={})
    assert created.status_code == 201
    chat = created.json()
    assert chat['mode'] == 'single' and chat['temporary'] is False
    assert (await client.get(f"{PATH}/{chat['id']}")).json() == chat
    stored = await connection.scalar(text('SELECT user_id FROM conversations WHERE id=:id'), chat)
    assert stored == owner
    assert (await client.post(PATH, json={'user_id': 'other'})).status_code == 422


async def test_t04_05(client, credentials):
    await sign_in(client, credentials)
    created = await client.post(PATH, json={})
    assert created.status_code == 201
    url = f"{PATH}/{created.json()['id']}"
    await sign_in(client, {**credentials, 'username': '乙' + credentials['username']})
    denied = await client.get(url)
    missing = await client.get(f'{PATH}/00000000-0000-0000-0000-000000000000')
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json()
    client.cookies.clear()
    assert (await client.get(url)).status_code == 401


async def test_t04_05_write_protection(client, credentials, connection):
    owner = await sign_in(client, credentials)
    for headers in [{'Origin': 'https://other.invalid'}, {'X-CSRF-Token': ''}]:
        assert (await client.post(PATH, json={}, headers=headers)).status_code == 403
    count = await connection.scalar(text('SELECT COUNT(*) FROM conversations WHERE user_id=:owner'), {'owner': owner})
    assert count == 0
