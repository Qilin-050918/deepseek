"""T27.09 专用：使用合成账号与文件，仅重启指定隔离项目的 Redis。"""
import asyncio
import subprocess
from uuid import uuid4

import httpx
import uvicorn
from fastapi import HTTPException

import local


async def exercise(app):
    from app.files.models import Upload
    from app.infra.cache import Cache
    from scripts.stack_db import check_identity

    async with app.state.sessions() as db:
        await (await db.connection()).run_sync(check_identity)
    base = 'http://127.0.0.1:18173'
    async with httpx.AsyncClient(base_url=base, headers={'Origin': base}, trust_env=False, timeout=25) as client:
        assert (await client.get('/')).status_code == 200
        assert (await client.get('/api/health')).json() == {'status': 'ok'}

        async def csrf():
            client.headers['X-CSRF-Token'] = (await client.get('/api/auth/csrf')).json()['csrf_token']

        await csrf()
        data = {'username': '演练' + uuid4().hex[:12], 'password': uuid4().hex}
        assert (await client.post('/api/auth/register', json=data)).status_code == 201
        assert (await client.post('/api/auth/login', json=data)).status_code == 200
        await csrf()
        cookie = client.cookies['session']
        chat = (await client.post('/api/conversations', json={})).json()['id']
        assert (await client.get('/api/conversations/' + chat + '/history')).status_code == 200
        content = b'T27 private data'
        upload = await client.post('/api/files', files={'files': ('demo.txt', content)})
        assert upload.status_code == 202
        key = upload.json()['items'][0]['id']
        path = '/api/files/' + key
        async with asyncio.timeout(15):
            while (await client.get(path)).json()['status'] != 'ready':
                await asyncio.sleep(0.1)
        async with app.state.sessions() as db:
            assert (await db.get(Upload, key)).backend == 'minio'
        assert (await client.get(path + '/download')).content == content
        print('前端、健康检查、普通历史、MinIO 原件下载通过')
        cache = app.state.cache
        peer = Cache.connect(app.state.settings.redis_url)
        source = uuid4().hex
        try:
            await cache.login(source, 2)
            await peer.login(source, 2)
            try:
                await cache.login(source, 2)
            except HTTPException as exc:
                assert exc.status_code == 429
            else:
                raise AssertionError('未触发共享限流')
        finally:
            await peer.close()
        assert (await client.post('/api/auth/logout')).status_code == 204
        client.cookies.set('session', cookie)
        assert (await client.get('/api/auth/me')).status_code == 401
        cmd = ['docker', '--context', 'desktop-linux', 'compose', '-p', 'zhizhou10-infra', '-f', 'compose.infra.yaml']
        if subprocess.check_output(cmd + ['ps', '--format', '{{.Name}}', 'redis']).strip() != b'zhizhou10-infra-redis-1':
            raise RuntimeError('不是预期的隔离服务，停止演练')
        subprocess.run(cmd + ['restart', 'redis'], check=True)
        subprocess.run(cmd + ['up', '-d', '--wait', '--no-recreate', 'redis'], check=True)
        assert (await client.get('/api/auth/me')).status_code == 401
        async with asyncio.timeout(10):
            while not await cache.call('ping'):
                await asyncio.sleep(0.1)
        assert (await client.get('/api/auth/me')).status_code == 401
        print('共享限流 429；重启前、重启后首次访问及重连后旧 JWT 均返回 401')


async def main():
    local.configure()
    app = local.application()
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=18173, log_level='warning'))
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(30):
            while not server.started:
                if task.done():
                    raise RuntimeError('本地应用未能启动')
                await asyncio.sleep(0.1)
        await exercise(app)
    finally:
        server.should_exit = True
        await task


if __name__ == '__main__':
    asyncio.run(main())
