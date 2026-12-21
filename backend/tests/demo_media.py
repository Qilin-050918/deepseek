"""第七课本机 Chrome 联调。外部视觉、对话、绘图均使用测试响应。"""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.async_api import expect

from demo_files import ROOT, login_page, main
from app.config import load_settings
from app.providers.types import ModelChunk
from test_images import Painter
from test_media import make_media
from test_single import request_tool
from test_vision import Vision, picture, scan


class Offline:
    async def decide(self, route, messages, tools, **options):
        query = messages[-1]['content']
        if query in ('学习讲义','偏蓝') and any(t.name == 'search_knowledge' for t in tools):
            return request_tool('search_knowledge', query=query)

    async def generate(self, route, messages, **options):
        context = messages[-1]['content']
        if '工具返回' in context and '第 2 页' in context and '学习讲义' in context:
            yield ModelChunk(text='扫描页文字为“学习讲义”。[资料 1]')
        elif '工具返回' in context and '偏蓝' in context and '画面 00:' in context:
            yield ModelChunk(text='视频采样画面偏蓝。[资料 1]')
        elif '先蓝后红' in str(messages):
            yield ModelChunk(text='模拟视觉对比：先蓝后红。')
        else:
            yield ModelChunk(text='未取得对应的识别结果。')


painter = Painter()
vision = Vision()


def configure(app):
    app.state.provider = Offline()
    app.state.painter = painter
    app.state.vision = vision


async def scenario(browser, name):
    page, button = await login_page(browser, name)
    page.set_default_timeout(30000)
    await button('调用说明').click()
    await button('确认并预检').click()
    await page.locator('.composer input[type=file]').set_input_files([
        {'name': color + '.png', 'mimeType':'image/png', 'buffer':picture(color)} for color in ('blue', 'red')])
    await expect(page.locator('.uploads a[download], .uploads a[href$="/download"]')).to_have_count(2)
    await page.locator('.consent input').check()

    async def send(query):
        await page.locator('.composer textarea').fill(query)
        await button('发送').click()

    await send('这两张图片有什么区别？')
    await page.get_by_text('模拟视觉对比：先蓝后红。').wait_for()
    assert len(vision.calls) == 1 and len(vision.calls[0]) == 2
    print('已验证双图模拟视觉问答')
    await button('管理知识库').click()
    await page.get_by_placeholder('知识库名称').fill('多模态讲义')
    await button('新建知识库').click()
    with TemporaryDirectory() as folder:
        video = make_media(Path(folder), 'mp4', load_settings())
        await page.locator('.knowledge input[type=file]').set_input_files([
            {'name':'讲义.pdf', 'mimeType':'application/pdf', 'buffer':scan('学习讲义')},
            {'name':'蓝色.mp4', 'mimeType':'video/mp4', 'buffer':video.read_bytes()}])
    await button('确认入库').click()
    await expect(page.get_by_text('生效版本 1', exact=False)).to_have_count(2, timeout=25000)
    await button('关闭').click()
    await page.get_by_label('选择知识库', exact=True).select_option(label='多模态讲义')
    await expect(page.get_by_label('选择知识库', exact=True)).not_to_have_value('')
    for query, fragment in [('学习讲义','#page=2'),('偏蓝','#t=0')]:
        await send(query)
        link = page.locator(f'.transcript a[href$="{fragment}"]')
        await link.wait_for()
        print(await link.inner_text())
    await send('请画一张蓝色方块')
    await button('检查提示词并绘图').click()
    assert not painter.calls
    await button('优化提示词').click()
    await button('还原原文').click()
    await button('确认生成一张').click()
    await page.get_by_text('已模拟生成一张图片，未调用真实绘图服务。').wait_for()
    img = page.get_by_alt_text('预览生成图片')
    await expect(img).to_be_visible()
    src = await img.get_attribute('src')
    assert src.startswith('/api/images/') and src.endswith('/preview')
    from demo_files import ORIGIN
    preview = await page.request.get(ORIGIN + src)
    async with page.expect_download() as download:
        await page.get_by_text('下载图片', exact=True).click()
    path = await (await download.value).path()
    assert path.read_bytes() == await preview.body() == painter.data
    await page.reload()
    await expect(page.get_by_alt_text('预览生成图片')).to_be_visible()
    await button('AI 绘画').click()
    await expect(page.get_by_alt_text('预览绘图作品')).to_be_visible()
    assert len(painter.calls) == 1
    print('确认一次，固定测试图预览、下载、刷新和作品库一致')
    output = ROOT / '.superpowers/sdd/2026-12-18-agent-chat-steps'
    output.mkdir(parents=True, exist_ok=True)
    target = output / ('stage07-' + uuid4().hex[:8] + '.png')
    await page.screenshot(path=target)
    print(target)


if __name__ == '__main__':
    asyncio.run(main(scenario, configure))
