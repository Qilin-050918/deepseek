"""数据库连接和测试库的双重检查。"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import Settings


class Base(DeclarativeBase):
    pass


def verify_test_identity(database: str, account: str) -> None:
    if (database, account) != ('agent_chat_test', 'agent_test@127.0.0.1'):
        raise ValueError('实际连接不符合测试库与专用账号要求，停止操作')


async def check_test_connection(connection: AsyncConnection) -> None:
    result = await connection.execute(text('SELECT DATABASE(), CURRENT_USER()'))
    verify_test_identity(*result.one())


def make_engine(settings: Settings, *, testing: bool) -> AsyncEngine:
    url = settings.require_test_url() if testing else settings.database_url
    if not url:
        raise ValueError('缺少 DATABASE_URL')
    return create_async_engine(url.get_secret_value(), pool_pre_ping=True, hide_parameters=True)


async def session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.sessions
    if factory is None:
        raise HTTPException(503, '数据库未配置')
    async with factory() as db:
        yield db


Database = Annotated[AsyncSession, Depends(session)]
