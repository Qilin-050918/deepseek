"""仅由 compose.test.yaml 显式选用，不在正常应用上注册调试接口。"""
import asyncio
import os

from fastapi.responses import StreamingResponse

from app.main import create_app
from app.providers.catalog import Catalog
from app.providers.types import ModelChunk, ModelSpec
from scripts.stack_db import check_url


class Offline:
    async def generate(self, route, messages, *, confirmed):
        yield ModelChunk(text='本地演练')
        await asyncio.sleep(0.15)
        yield ModelChunk(text='完成', usage={'total_tokens': 2})


def create_smoke_app():
    if os.environ.get('ZZ_ISOLATED_TEST') != '1':
        raise RuntimeError('只允许在隔离测试栈启用')
    check_url(os.environ['DATABASE_URL'])
    app = create_app()
    app.state.provider = Offline()
    app.state.painter = app.state.search = app.state.vision = None
    app.state.catalog = Catalog([ModelSpec(alias='offline', label='隔离演练', model_id='local/demo',
                                           verified=True)], configured=True)

    @app.get('/api/_smoke/stream', include_in_schema=False)
    async def stream():
        async def frames():
            yield 'data: {"type":"answer.delta","data":{"text":"首段"}}\n\n'
            await asyncio.sleep(0.7)
            yield 'data: {"type":"run.completed","data":{}}\n\n'
        return StreamingResponse(frames(), media_type='text/event-stream', headers={'Cache-Control':'no-store'})

    return app
