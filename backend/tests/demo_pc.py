"""第八课：独立测试库、两个 Chrome 上下文、无云端模型。"""
import asyncio
from uuid import uuid4

from demo_files import ORIGIN, ROOT, ModelChunk, ModelSpec, expect, login_page, main


class Offline:
    async def generate(self, route, messages, **options):
        if messages[-1]['content'] == '追问':
            assert messages[-2]['content'] == '候选乙：先阅读，再练习。'
            yield ModelChunk(text='只沿用乙回答。')
        elif route.alias == 'second':
            yield ModelChunk(text='候选乙：先阅读，再练习。',usage={'total_tokens':16})
        else:
            yield ModelChunk(text='## 练习步骤\n\n计算 $x^2$，检查结果。\n\n```mermaid\nflowchart LR\n A[阅读] --> B[练习]\n```\n\n')
            yield ModelChunk(text='```python\nprint("'+'长代码'*60+'")\n```\n![禁用](https://example.invalid/t.png)',usage={'total_tokens':72})


def configure(app):
    app.state.provider = Offline()
    app.state.catalog.models['local'] = ModelSpec(alias='local',label='本机演示甲',model_id='local/a',verified=True)
    app.state.catalog.models['second'] = ModelSpec(alias='second',label='本机演示乙',model_id='local/b',verified=True)


async def exercise(browser, name):
    password = uuid4().hex
    page,button = await login_page(browser,name,password)
    errors, external = [], []
    page.on('pageerror', lambda error:errors.append(str(error)))
    async def local(route):
        if route.request.url.startswith(ORIGIN+'/'):
            await route.continue_()
        else:
            external.append(route.request.url)
            await route.abort()
    await page.route('**/*',local)
    await page.set_viewport_size({'width':1440,'height':900})
    await button('个人设置').click()
    dialog = page.get_by_role('dialog')
    for label,value in [('外观','dark'),('主题色','teal'),('布局','document'),('代码主题','light'),
                        ('发送键','enter'),('聊天宽度','920'),('字号','18')]:
        await dialog.get_by_label(label).select_option(value)
    await dialog.get_by_label('默认展开执行面板').check()
    await button('保存设置').click()
    await page.locator('#trace').wait_for()
    await page.get_by_label('对比模型').select_option('second')
    await page.locator('textarea').fill('给我练习步骤')
    async def preflight():
        await button('调用说明').click()
        await button('确认并预检').click()
        await page.locator('#model-notice').wait_for(state='hidden')
    await preflight()
    await expect(button('发送')).to_be_disabled()
    await page.get_by_label('确认本轮两路调用').check()
    await page.locator('textarea').press('Enter')
    await button('采用 second').wait_for()
    await page.locator('.comparison .katex').wait_for()
    print('图形及文字：',await page.locator('.markup svg').evaluate_all('els=>els.map(e=>[e.id,e.textContent.slice(0,100)])'))
    await expect(page.locator('.markup svg text').first).to_be_visible()
    await expect(page.locator('.markup svg').first).to_contain_text('练习')
    arrow = await page.locator('.markup svg .flowchart-link .marker').first.evaluate('e=>getComputedStyle(e).fill')
    assert arrow != 'none', '箭头缺少填充颜色'
    await expect(page.locator('.comparison .snippet')).to_have_count(1)
    code=page.locator('.snippet pre')
    assert await code.evaluate('e=>e.scrollWidth>e.clientWidth')
    async with page.expect_download() as download:
        await button('下载代码').click()
    assert (await download.value).suggested_filename=='snippet.py'
    await button('折叠代码').click()
    await button('展开代码').click()
    await expect(code).to_contain_text('长代码')
    await page.locator('textarea').fill('追问')
    await expect(button('发送')).to_be_disabled()
    for width,height in [(1440,900),(1024,768)]:
        await page.set_viewport_size({'width':width,'height':height})
        if width==1024:
            await expect(page.locator('#trace')).to_have_count(0)
        await expect(page.locator('textarea')).to_be_editable()
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight')
        assert await page.locator('.transcript').evaluate('e=>e.scrollWidth<=e.clientWidth && e.clientHeight>100')
        await page.locator('.transcript').evaluate('e=>e.scrollTop=0')
        out=ROOT/'.superpowers'/'sdd'/'2026-12-18-agent-chat-steps'/f'stage08-{width}-{uuid4().hex[:8]}.png'
        await page.screenshot(path=out)
        print(out)
    await page.reload()
    await button('采用 second').wait_for()
    await button('采用 second').click()
    await page.get_by_text('已采用',exact=True).wait_for()
    await button('赞').click()
    await expect(button('赞')).to_have_attribute('aria-pressed','true')
    await button('踩').click()
    await expect(button('踩')).to_have_attribute('aria-pressed','true')
    await button('收藏回答').click()
    await button('取消收藏回答').wait_for()
    await page.locator('textarea').fill('追问')
    await preflight()
    await button('发送').click()
    await page.get_by_text('只沿用乙回答。',exact=True).wait_for()
    await page.evaluate("""() => {
      const synth = window.speechSynthesis
      const speak = synth.speak.bind(synth)
      const cancel = synth.cancel.bind(synth)
      window.playback = {calls:0, stopped:0}
      synth.speak = utterance => {
        playback.calls++
        playback.local = utterance.voice?.localService
        playback.language = utterance.voice?.lang
        utterance.addEventListener('start',()=>{playback.started=true})
        utterance.addEventListener('error',e=>{playback.error=e.error})
        speak(utterance)
      }
      synth.cancel = () => {playback.stopped++; cancel()}
    }""")
    await button('朗读').last.click()
    if not await page.evaluate('playback.calls'):
        await page.get_by_text('没有可用的本地中文语音',exact=False).wait_for()
    else:
        await page.wait_for_function('playback.started || playback.error')
        info=await page.evaluate('playback')
        assert info['local'] and info['language'].startswith('zh') and info.get('started'),info
        await button('停止朗读').click()
        assert await page.evaluate('playback.stopped===1')
    await expect(page.locator('.message-actions').last).not_to_contain_text('朗读失败')
    print('实际浏览器语音事件：',await page.evaluate('playback'))
    await page.reload()
    await button('取消收藏回答').wait_for()
    await expect(button('踩').first).to_have_attribute('aria-pressed','true')
    other=await browser.new_page(viewport={'width':1440,'height':900})
    await other.goto(ORIGIN)
    await other.locator('input[name=username]').fill(name)
    await other.locator('input[name=password]').fill(password)
    await other.get_by_role('button',name='登录',exact=True).click()
    await other.locator('#trace').wait_for()
    await expect(other.locator('.workspace')).to_have_attribute('data-theme','dark')
    await expect(other.locator('.workspace')).to_have_attribute('data-layout','document')
    await expect(other.locator('.workspace')).to_have_attribute('data-accent','teal')
    assert not errors and not external,(errors,external)
    print('双路确认、两种 PC 尺寸、刷新后采用、反馈、追问和跨浏览器设置通过；页面外部请求为 0')


if __name__ == '__main__':
    asyncio.run(main(exercise,configure))
