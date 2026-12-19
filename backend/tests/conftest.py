"""集成用例只在已核验的测试库上运行，外层事务始终回滚。"""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import load_settings
from app.db import check_test_connection, make_engine

ORIGIN = 'http://127.0.0.1:5173'


@pytest.fixture
def credentials():
    return {'username': '测试' + uuid4().hex[:16], 'password': 'Test-only-pass-123'}


@pytest_asyncio.fixture
async def connection():
    engine = make_engine(load_settings(), testing=True)
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            try:
                await check_test_connection(conn)
                yield conn
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def app(connection, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv('LOGIN_LIMIT', '2')
    monkeypatch.setenv('JWT_SECRET', 'test-only-secret-not-used-for-real-accounts')
    application = create_app(testing=True)
    async with application.router.lifespan_context(application):
        application.state.sessions = async_sessionmaker(
            connection, expire_on_commit=False, join_transaction_mode='create_savepoint'
        )
        yield application


@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN,
                           headers={'Origin': ORIGIN}) as http:
        http.headers['X-CSRF-Token'] = (await http.get('/api/auth/csrf')).json()['csrf_token']
        yield http
