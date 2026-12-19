"""T03：认证与测试库隔离。"""

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.config import load_settings


@pytest.mark.parametrize('target', [
    '',
    'mysql+asyncmy://agent_test:fake@127.0.0.1:3306/agent_chat',
    'mysql+asyncmy://agent_test:fake@127.0.0.1:3306/agent_chat_test_backup',
    'mysql+asyncmy://agent_test:fake@127.0.0.1:3306/agent_chat_test?db=agent_chat',
    'mysql+asyncmy://agent_test:fake@remote.invalid:3306/agent_chat_test',
    'mysql+asyncmy://root:fake@127.0.0.1:3306/agent_chat_test',
    'mysql+asyncmy://agent_test:fake@127.0.0.1:bad/agent_chat_test',
    'mysql+asyncmy://agent_test:fake@127.0.0.1:3306/agent_chat_test#other',
], ids=['missing', 'development', 'similar', 'override', 'remote', 'root', 'bad-port', 'fragment'])
def test_t03_01(monkeypatch, tmp_path, target):
    """误用开发库、远程地址或管理员时，在建立连接之前就拒绝。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('DATABASE_URL', 'mysql+asyncmy://agent_dev:fake@127.0.0.1:3306/agent_chat')
    monkeypatch.setenv('TEST_DATABASE_URL', target)
    settings = load_settings()
    with pytest.raises(ValueError, match='TEST_DATABASE_URL') as error:
        settings.require_test_url()
    assert 'fake' not in str(error.value)


def test_t03_01_local_settings(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ('TEST_DATABASE_URL', 'DATABASE_URL', 'JWT_SECRET'):
        monkeypatch.delenv(name, raising=False)
    url = 'mysql+asyncmy://agent_test:local%40fake@127.0.0.1:3306/agent_chat_test'
    (tmp_path / '.env').write_text(
        f'TEST_DATABASE_URL={url}\nDATABASE_URL=dev-fake\nJWT_SECRET=jwt-fake\n', encoding='utf-8'
    )
    settings = load_settings()
    assert settings.require_test_url().get_secret_value() == url
    assert settings.database_url.get_secret_value() == 'dev-fake'
    assert settings.jwt_secret.get_secret_value() == 'jwt-fake'
    assert 'fake' not in repr(settings)


@pytest.mark.parametrize('identity', [('agent_chat', 'agent_test@127.0.0.1'),
                                      ('agent_chat_test', 'agent_dev@127.0.0.1')])
def test_t03_01_actual_connection(identity):
    from app.db import verify_test_identity

    with pytest.raises(ValueError, match='测试库'):
        verify_test_identity(*identity)


@pytest.mark.asyncio
async def test_t03_03(client, credentials):
    response = await client.post('/api/auth/register', json=credentials)
    assert response.status_code == 201
    data = response.json()
    assert set(data) == {'id', 'username'}
    assert data['id'] and data['username'] == credentials['username']
    assert credentials['password'] not in response.text


@pytest.mark.asyncio
async def test_t03_04(client, credentials, connection):
    assert (await client.post('/api/auth/register', json=credentials)).status_code == 201
    response = await client.post('/api/auth/register', json=credentials)
    assert response.status_code == 409
    assert await connection.scalar(text('SELECT COUNT(*) FROM users WHERE username=:username'), credentials) == 1


@pytest.mark.asyncio
async def test_t03_05(client, credentials, connection):
    await client.post('/api/auth/register', json=credentials)
    stored = await connection.scalar(text('SELECT password_hash FROM users WHERE username=:username'), credentials)
    assert stored and stored.startswith('$argon2id$') and stored != credentials['password']


@pytest.mark.asyncio
async def test_t03_03_invalid_input(client):
    response = await client.post('/api/auth/register', json={'username': '  ', 'password': 'private'})
    assert response.status_code == 422
    assert set(response.json()) == {'code', 'message'}
    assert 'private' not in response.text


@pytest_asyncio.fixture
async def signed_in(client, credentials):
    registered = await client.post('/api/auth/register', json=credentials)
    response = await client.post('/api/auth/login', json=credentials)
    assert response.status_code == 200
    assert response.json() == registered.json()
    client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']
    return response


@pytest.mark.asyncio
async def test_t03_06(client, signed_in):
    cookie = signed_in.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=lax' in cookie and 'max-age=1800' in cookie
    assert client.cookies['session'] not in signed_in.text
    me = await client.get('/api/auth/me')
    assert me.status_code == 200 and me.json() == signed_in.json()


@pytest.mark.asyncio
async def test_t03_07(client, credentials, connection):
    user = (await client.post('/api/auth/register', json=credentials)).json()
    response = await client.post('/api/auth/login', json={**credentials, 'password': 'wrong-password'})
    assert response.status_code == 401 and 'session' not in client.cookies
    assert await connection.scalar(text('SELECT COUNT(*) FROM login_sessions WHERE user_id=:id'), user) == 0
    unknown = await client.post('/api/auth/login', json={**credentials, 'username': 'missing-' + user['id'][:8]})
    assert unknown.status_code == 401 and unknown.json() == response.json()


@pytest.mark.asyncio
async def test_t03_08(client, signed_in, monkeypatch):
    import time
    future = time.time() + 1801
    monkeypatch.setattr('app.auth.service.now', lambda: future)
    assert (await client.get('/api/auth/me')).status_code == 401


@pytest.mark.asyncio
async def test_t03_09(client, signed_in):
    old_cookie = client.cookies['session']
    assert (await client.post('/api/auth/logout')).status_code == 204
    assert 'session' not in client.cookies
    client.cookies.set('session', old_cookie)
    assert (await client.get('/api/auth/me')).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['missing', 'origin', 'mismatch'])
async def test_t03_10(client, credentials, connection, failure):
    if failure == 'missing':
        client.headers.pop('X-CSRF-Token', None)
    elif failure == 'origin':
        client.headers['Origin'] = 'https://other.invalid'
    else:
        client.headers['X-CSRF-Token'] = 'wrong-token'
    response = await client.post('/api/auth/register', json=credentials)
    assert response.status_code == 403
    assert not await connection.scalar(text('SELECT id FROM users WHERE username=:username'), credentials)


@pytest.mark.asyncio
async def test_t03_10_rotation(client, credentials):
    before = await client.get('/api/auth/csrf')
    assert before.status_code == 200
    old = before.json()['csrf_token']
    client.headers['X-CSRF-Token'] = old
    assert (await client.post('/api/auth/register', json=credentials)).status_code == 201
    assert (await client.post('/api/auth/login', json=credentials)).status_code == 200
    assert (await client.get('/api/auth/csrf')).json()['csrf_token'] != old
    assert (await client.post('/api/auth/logout')).status_code == 403
    assert (await client.get('/api/auth/me')).status_code == 200


@pytest.mark.asyncio
async def test_t03_11(client, credentials, monkeypatch):
    instant = 1000
    monkeypatch.setattr('app.auth.service.now', lambda: instant)
    for expected in (401, 401, 429):
        response = await client.post('/api/auth/login', json=credentials)
        assert response.status_code == expected
    instant += 61
    assert (await client.post('/api/auth/login', json=credentials)).status_code == 401
