"""FastAPI 应用入口。"""

import asyncio
from time import monotonic
from contextlib import AsyncExitStack, asynccontextmanager

from pathlib import Path
from tempfile import TemporaryDirectory

from app.media.images import Painter
from app.media.routes import router as images_router
from app.kb.index import Knowledge
from app.kb.routes import router as knowledge_router
from app.files.jobs import Jobs
from app.infra.cache import Cache, recovery_owner
from app.infra.objects import MinioStorage, StorageError
from app.files.routes import router as files_router

from app.memory.ephemeral import TemporaryStore
from app.memory.routes import router as memory_router
from app.memory.vectors import Vectors

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.exceptions import HTTPException

from app.agents.search import Tavily
from app.auth.preferences import router as preferences_router
from app.auth.routes import router as auth_router
from app.auth.service import protect_writes
from app.chat.routes import router as chat_router
from app.chat.trash import purge_due, utcnow
from app.config import load_settings
from app.db import check_test_connection, make_engine
from app.providers.catalog import Catalog
from app.providers.routes import router as models_router
from app.runs.routes import router as runs_router
from app.runs.stream import recover


def create_app(*, testing: bool = False) -> FastAPI:
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.sessions = None
        if not testing and not settings.database_url:
            yield  # 健康检查不依赖数据库
            return
        engine = make_engine(settings, testing=testing)
        resources = AsyncExitStack()
        resources.push_async_callback(engine.dispose)
        resources.push_async_callback(app.state.cache.close)
        try:
            if testing:
                async with engine.connect() as connection:
                    await check_test_connection(connection)
            app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
            # 兼容尚未升级的开发库；启动时仅收尾上一次进程遗留的运行，不重发。
            async with engine.connect() as conn:
                ready = await conn.run_sync(lambda sync: inspect(sync).has_table('runs'))

            scratch = TemporaryDirectory() if testing else None
            files = app.state.files = Jobs(app.state, Path(scratch.name) if scratch else settings.storage_root)
            if not testing:
                files.objects = MinioStorage.connect(settings)
                if files.objects:
                    await asyncio.to_thread(files.objects.prepare)
            app.state.temporary.cleanup = files.close_chat
            async with engine.connect() as conn:
                has_files = await conn.run_sync(lambda sync: inspect(sync).has_table('uploads'))
                has_kb = await conn.run_sync(lambda sync: inspect(sync).has_table('kb_documents'))

            async def initialize():
                if ready:
                    await recover(app.state.sessions)
                if has_kb:
                    await app.state.knowledge.recover()
                if has_files:
                    await files.recover()

            if testing:
                await initialize()
                owner = True
            else:
                owner = await resources.enter_async_context(recovery_owner(app.state.sessions, initialize))

            async def expire_idle():
                while True:
                    await asyncio.sleep(30)
                    app.state.temporary.expire(monotonic())
                    if files.pending_paths:
                        try:
                            await files.retry_removals()
                        except SQLAlchemyError:
                            pass

            async def purge_trash():
                while True:
                    try:
                        async with app.state.sessions() as db:
                            await purge_due(db, utcnow(), None)
                        if has_kb:
                            await app.state.knowledge.cleanup()
                            from app.files.attachments import collect
                            async with app.state.sessions() as db:
                                await collect(db, files)
                            await files.expire(utcnow())
                    except SQLAlchemyError:
                        # 暂时断连时下一轮继续，不影响临时会话清理。
                        pass
                    await asyncio.sleep(3600)

            cleaners = [asyncio.create_task(expire_idle())]
            if ready and owner and not testing:
                async with engine.connect() as conn:
                    migrated = await conn.run_sync(lambda sync: inspect(sync).has_table('chat_summaries'))
                if migrated:
                    cleaners.append(asyncio.create_task(purge_trash()))
            try:
                yield
            finally:
                for cleaner in cleaners:
                    cleaner.cancel()
                await asyncio.gather(*cleaners, return_exceptions=True)
                for chat in list(app.state.temporary.chats.values()):
                    app.state.temporary.close(chat.scope)
                files.closing = True
                for worker in list(files.workers.values()):
                    worker.cancel()
                await asyncio.gather(*files.tasks.values(), return_exceptions=True)
                if scratch:
                    scratch.cleanup()
        finally:
            await resources.aclose()

    app = FastAPI(title=settings.app_name, lifespan=lifespan, dependencies=[Depends(protect_writes)])
    app.state.settings = settings
    app.state.login_attempts = {}
    app.state.cache = Cache.connect(None if testing else settings.redis_url)
    app.state.provider = None
    search_key = settings.tavily_api_key
    app.state.search = Tavily(search_key) if not testing and search_key and search_key.get_secret_value().strip() else None
    app.state.stops = {}
    app.state.temporary = TemporaryStore(app.state.stops)
    key = settings.siliconflow_api_key
    app.state.catalog = Catalog.load(settings.model_catalog, configured=bool(
        not testing and key and key.get_secret_value().strip()
    ))
    app.state.vectors = Vectors(None if testing else settings.chroma_root)
    from app.media.vision import Vision
    app.state.vision = Vision(settings) if not testing and settings.verified_vision_model and key else None
    app.state.knowledge = Knowledge(app.state)
    app.state.painter = Painter(settings) if (not testing and key and key.get_secret_value().strip()
        and settings.verified_image_model and settings.image_download_hosts) else None
    app.include_router(images_router)
    app.include_router(knowledge_router)
    app.include_router(files_router)
    app.include_router(memory_router)
    app.include_router(models_router)
    app.include_router(auth_router)
    app.include_router(preferences_router)
    app.include_router(chat_router)
    app.include_router(runs_router)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse({'code': exc.status_code, 'message': exc.detail},
                            status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # 不返回校验错误中的原始输入，尤其是密码。
        return JSONResponse({'code': 422, 'message': '请检查输入内容'}, status_code=422)

    @app.exception_handler(StorageError)
    async def unavailable_storage(request: Request, exc: StorageError):
        return JSONResponse({'code': 503, 'message': '文件存储服务不可用，请稍后重试'}, status_code=503)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        return JSONResponse({'code': 503, 'message': '数据库不可用，请检查连接和表结构'}, status_code=503)

    @app.get('/api/health', summary='检查后端是否运行')
    async def health_check() -> dict[str, str]:
        return {'status': 'ok'}

    return app


app = create_app()
