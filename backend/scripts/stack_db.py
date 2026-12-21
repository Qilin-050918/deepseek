"""只升级 Compose 的专用库，不读取开发机的 .env 或 TEST_DATABASE_URL。"""
import asyncio
import os
import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def check_url(url):
    if not re.fullmatch(r'mysql\+asyncmy://zz_app:[0-9a-f]{64}@(?:127\.0\.0\.1:13306|db:3306)/zhizhou_stack', url):
        raise ValueError('只允许本项目独立的 Compose 数据库')


def check_identity(conn):
    check_url(conn.engine.url.render_as_string(hide_password=False))
    if tuple(conn.execute(text('SELECT DATABASE(), CURRENT_USER()')).one()) != ('zhizhou_stack', 'zz_app@%'):
        raise ValueError('Compose 数据库实际身份不符，停止操作')


def upgrade(conn):
    check_identity(conn)
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    config.attributes['stack_connection'] = conn
    command.upgrade(config, 'head')
    print('Compose 独立库版本：', conn.scalar(text('SELECT version_num FROM alembic_version')))


async def migrate():
    url = os.environ['DATABASE_URL']
    check_url(url)
    engine = create_async_engine(url, hide_parameters=True)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(migrate())
