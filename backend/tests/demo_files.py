"""可复现的第六课联调。只运行本机测试服务，浏览器使用独立临时配置。"""
import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4

import uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.async_api import async_playwright, expect
from sqlalchemy import delete

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.auth.models import User
from app.main import create_app
from app.providers.catalog import Catalog
from app.providers.types import ModelChunk, ModelSpec
from test_extract import lecture
from test_single import request_tool

ORIGIN = 'http://127.0.0.1:18766'


class Offline:
    async def decide(self, route, messages, tools, **options):
        if 'search_knowledge' in [t.name for t in tools] and '工具返回' not in messages[-1]['content']:
            return request_tool('search_knowledge', query='ORANGE-72')

    async def generate(self, route, messages, **options):
        if 'Graph routing: ORANGE-72' not in str(messages):
            yield ModelChunk(text='本轮没有取得讲义原文。')
        elif '工具返回' in messages[-1]['content']:
            yield ModelChunk(text='讲义中的路由代号是 ORANGE-72。[资料 1]')
        else:
            yield ModelChunk(text='临时附件第二页：ORANGE-72。')


async def login_page(browser, name, password=None):
    page = await browser.new_page(viewport={'width': 1280, 'height': 820})
    page.set_default_timeout(12000)
    page.on('pageerror', lambda error: print('浏览器异常', error))
    page.on('response', lambda response: print(response.status, response.url) if response.status >= 400 else None)
    page.on('dialog', lambda dialog: asyncio.create_task(dialog.accept()))
    button = lambda label: page.get_by_role('button', name=label, exact=True)
    await page.goto(ORIGIN)
    await page.get_by_text('还没有账号？注册').click()
    password = password or uuid4().hex
    for field, value in [('username',name),('password',password),('confirm',password)]:
        await page.locator(f'input[name={field}]').fill(value)
    await button('注册').click()
    await button('登录').wait_for()
    await page.locator('input[name=username]').fill(name)
    await page.locator('input[name=password]').fill(password)
    await button('登录').click()
    await button('临时对话').wait_for()
    return page, button


async def exercise(browser, name):
    page, button = await login_page(browser, name)
    file = {'name':'讲义.pdf', 'mimeType':'application/pdf', 'buffer':lecture()}

    async def ask():
        await page.locator('textarea').fill('讲义中路由代号是什么？')
        if await button('调用说明').count() and not await page.get_by_text('Ctrl + Enter 发送').count():
            await button('调用说明').click()
            await button('确认并预检').click()
        await button('发送').click()
        await button('发送').wait_for()

    await button('临时对话').click()
    await button('关闭临时对话').wait_for()
    await page.locator('.composer input[type=file]').set_input_files(file)
    await page.locator('.uploads').get_by_text('就绪', exact=False).first.wait_for()
    await ask()
    await page.get_by_text('临时附件第二页：ORANGE-72。').wait_for()
    print('临时附件已读')
    await button('关闭临时对话').click()
    await button('管理知识库').click()
    await page.get_by_placeholder('知识库名称').fill('第六课')
    await button('新建知识库').click()
    await page.locator('.knowledge input[type=file]').set_input_files(file)
    await button('确认入库').click()
    await page.get_by_text('生效版本 1', exact=False).wait_for(timeout=20000)
    await button('关闭').click()
    await button('新建对话').click()
    await button('加载知识库').click()
    await page.get_by_label('选择知识库', exact=True).select_option(label='第六课')
    await expect(page.get_by_label('选择知识库', exact=True)).not_to_have_value('')
    await ask()
    link = page.locator('.transcript a[href$="#page=2"]')
    await expect(link).to_contain_text('讲义.pdf · 第 2 页')
    await page.reload()
    await expect(link).to_contain_text('讲义.pdf · 第 2 页')
    await expect(page.get_by_label('选择知识库', exact=True)).not_to_have_value('')
    print('刷新后引用：', await link.inner_text())
    output = ROOT / '.superpowers' / 'sdd' / '2026-12-18-agent-chat-steps'
    output.mkdir(parents=True, exist_ok=True)
    image = output / ('stage06-' + uuid4().hex[:8] + '.png')
    await page.screenshot(path=image)
    print(image)
    await button('管理知识库').click()
    await button('删除文档').click()
    await page.get_by_text('暂无文档').wait_for()
    await button('关闭').click()
    await ask()
    await page.get_by_text('本轮没有取得讲义原文。').wait_for()
    await expect(page.locator('.transcript article').last.locator('.sources')).to_have_count(0)
    print('删除后新回答无引用，历史回答原样保留')


async def main(scenario=exercise, configure=None):
    os.environ.update(FRONTEND_ORIGIN=ORIGIN, JWT_SECRET=uuid4().hex)
    app = create_app(testing=True)
    app.state.provider = Offline()
    app.state.catalog = Catalog([ModelSpec(alias='local', label='离线演示', model_id='local/test',
                                          tools=True, verified=True)], configured=True)
    if configure:
        configure(app)
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=18766, log_level='warning'))
    task = asyncio.create_task(server.serve())
    name = '演示' + uuid4().hex[:12]
    try:
        async with asyncio.timeout(15):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError('测试服务未启动')
                await asyncio.sleep(.05)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel='chrome', headless=True)
            try:
                await scenario(browser, name)
            finally:
                await browser.close()
    finally:
        try:
            if server.started:
                async with app.state.sessions.begin() as db:
                    await db.execute(delete(User).where(User.username == name))
        finally:
            server.should_exit = True
            await task


if __name__ == '__main__':
    asyncio.run(main())
