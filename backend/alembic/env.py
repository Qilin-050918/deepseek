"""在线迁移只允许独立测试库或双重校验的 Compose 专用连接；--sql 仅生成供管理员审阅的 SQL。"""

import asyncio

from alembic import context
from sqlalchemy import Connection

from app.auth import models as auth_models
from app.chat import models as chat_models
from app.memory import models as memory_models
from app.files import models as file_models
from app.kb import models as kb_models
from app.media import models as media_models
from app.runs import models as run_models
from app.config import load_settings
from app.db import Base, check_test_connection, make_engine


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def online() -> None:
    engine = make_engine(load_settings(), testing=True)
    try:
        async with engine.begin() as connection:
            await check_test_connection(connection)
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(dialect_name='mysql', target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif (stack := context.config.attributes.get('stack_connection')) is not None:
    from scripts.stack_db import check_identity
    check_identity(stack)
    migrate(stack)
else:
    asyncio.run(online())
