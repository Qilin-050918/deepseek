"""三种模式的 Chrome 实测。完整栈仅对本次新建的本机演练项目运行。"""
import asyncio
import sys
from uuid import uuid4

import uvicorn
from playwright.async_api import async_playwright

import demo_files

sys.path.insert(0, str(demo_files.ROOT / 'deploy'))
import local


async def confirm(browser, name):
    origin = demo_files.ORIGIN
    page, button = await demo_files.login_page(browser, name)
    health = await page.request.get(origin + '/api/health')
    assert health.status == 200 and await health.json() == {'status':'ok'}
    async with page.expect_response(lambda r: r.url == origin + '/api/conversations' and r.request.method == 'POST') as result:
        await button('新建对话').click()
    response = await result.value
    assert response.status == 201
    chat = (await response.json())['id']
    url = origin + '/api/conversations/' + chat + '/history'
    history = await page.request.get(url)
    assert history.status == 200 and (await history.json())['id'] == chat
    await page.get_by_text('服务已连接', exact=True).first.wait_for()
    out = demo_files.ROOT / '.superpowers/sdd/2026-12-18-agent-chat-steps'
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'stage10-{origin[-5:]}-{uuid4().hex[:6]}.png'
    await page.screenshot(path=path)
    print(origin, '注册登录、前端、健康、普通会话创建与读取通过', path.name)
    await page.context.close()


async def main():
    local.check_demo_stack()
    await demo_files.main(confirm)
    # 普通应用不使用测试入口；切换工作目录，避免读取 backend/.env。
    local.configure()
    from app.main import create_app
    from fastapi.staticfiles import StaticFiles
    from app.db import make_engine
    from scripts.stack_db import check_identity
    app = create_app()
    engine = make_engine(app.state.settings, testing=False)
    try:
        async with engine.connect() as conn:
            await conn.run_sync(check_identity)
    finally:
        await engine.dispose()
    app.mount('/', StaticFiles(directory=demo_files.ROOT/'frontend/dist', html=True))
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=18173, log_level='warning'))
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(30):
            while not server.started:
                if task.done():
                    raise RuntimeError('模式二未能启动')
                await asyncio.sleep(.1)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel='chrome', headless=True)
            try:
                for port in [18173, 18080]:
                    if port == 18080:
                        local.check_demo_stack()
                    demo_files.ORIGIN = f'http://127.0.0.1:{port}'
                    await confirm(browser, '演练'+uuid4().hex[:12])
            finally:
                await browser.close()
    finally:
        server.should_exit = True
        await task


if __name__ == '__main__':
    asyncio.run(main())
