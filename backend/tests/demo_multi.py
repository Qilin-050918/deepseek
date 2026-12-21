"""第九课：同一知识库、同一问题、同一离线模型，分别验证正常运行与检索故障。"""
import asyncio
import json
from time import monotonic
from uuid import uuid4

from demo_files import ROOT, ModelChunk, expect, lecture, login_page, main, request_tool
from langchain.messages import AIMessage
from test_roles import job

QUESTION = '结合 LangGraph 最新文档与讲义，解释路由代号和用途。'


class Offline:
    def __init__(self):
        self.fail_search = False
        self.calls = []

    async def search(self, query):
        assert query == 'LangGraph 最新 文档', query
        if self.fail_search:
            raise TimeoutError('模拟超时')
        return [{'title':'流程路由示例（离线）', 'url':'https://example.org/routing',
                 'content':'路由将输入传给合适的处理节点。'}]

    async def decide(self, route, messages, tools, **kwargs):
        assert route.alias == 'local'
        tool_count = sum('以下是工具返回' in m['content'] for m in messages)
        if not tool_count:
            answer = request_tool('search_knowledge',query='ORANGE-72')
        elif tool_count == 1:
            answer = request_tool('search_public',query='LangGraph 最新 文档')
        else:
            answer = AIMessage(content='')
        answer.usage_metadata = {'input_tokens':3, 'output_tokens':1, 'total_tokens':4}
        self.calls.append('决策')
        return answer

    async def generate(self, route, messages, **options):
        assert route.alias == 'local'
        policy = messages[0]['content']
        if '任务规划' in policy:
            self.calls.append('规划')
            text = json.dumps({'tasks':[
                job('rag','docs',instruction='ORANGE-72'),
                job('search','web',instruction='LangGraph 最新文档'),
                job('chat','notes',['docs','web'],instruction='对照两份材料，解释路由作用'),
            ]},ensure_ascii=False)
        elif '专项任务' in policy:
            if '知识库' in policy:
                assert 'Graph routing: ORANGE-72' in repr(messages)
                self.calls.append('讲义')
                text = '讲义路由代号是 ORANGE-72。[资料 1]'
            elif '网页' in policy:
                assert '合适的处理节点' in repr(messages)
                self.calls.append('网页')
                text = '路由选择合适的处理节点。[网页 1]'
            else:
                assert 'ORANGE-72' in repr(messages) and '合适的处理节点' in repr(messages)
                self.calls.append('对照')
                text = '代号指向路由示例，作用是选择后续处理节点。'
        else:
            assert 'ORANGE-72' in repr(messages)
            self.calls.append('汇总' if '汇总主管' in policy else '回答')
            text = '讲义第 2 页给出的路由代号是 **ORANGE-72**。[资料 1]'
            if '合适的处理节点' in repr(messages):
                text += '\n\n路由根据输入选择合适的处理节点。[网页 1]'
        yield ModelChunk(text=text,usage={'total_tokens':9})


async def exercise(browser,name):
    page,button = await login_page(browser,name)
    await page.set_viewport_size({'width':1440,'height':900})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    await button('管理知识库').click()
    await page.get_by_placeholder('知识库名称').fill('第九课 · 讲义')
    await button('新建知识库').click()
    await page.locator('.knowledge input[type=file]').set_input_files(
        {'name':'讲义.pdf', 'mimeType':'application/pdf', 'buffer':lecture()})
    await button('确认入库').click()
    await page.get_by_text('生效版本 1',exact=False).wait_for(timeout=20000)
    await button('关闭').click()
    await button('执行过程').click()
    panel = page.locator('#trace')
    transcript = page.locator('.transcript')
    for fail in (False, True):
        for mode in ('single','multi'):
            model.fail_search = fail
            model.calls.clear()
            await page.get_by_label('新会话模式').select_option(mode)
            await button('新建对话').click()
            await expect(page.get_by_label('当前模式')).to_have_text('单智能体' if mode=='single' else '多智能体')
            await button('加载知识库').click()
            library = page.get_by_label('选择知识库',exact=True)
            await library.select_option(label='第九课 · 讲义')
            await expect(library).not_to_have_value('')
            await page.locator('textarea').fill(QUESTION)
            if not await page.get_by_text('Ctrl + Enter 发送').count():
                await button('调用说明').click()
                await button('确认并预检').click()
            start = monotonic()
            await button('发送').click()
            await button('重新回答').wait_for()
            elapsed = round((monotonic()-start)*1000)
            await expect(transcript).to_contain_text('未核实' if fail else '合适的处理节点')
            if fail and mode=='single':
                await expect(transcript.locator('.sources')).to_have_count(0)
            else:
                await expect(transcript).to_contain_text('ORANGE-72')
                await expect(transcript.locator('a[href$="#page=2"]')).to_have_count(1)
            await expect(transcript.locator('a[href^="https:"]')).to_have_count(0 if fail else 1)
            if mode=='multi':
                await expect(panel.locator('[data-task]')).to_have_count(3)
                await expect(panel.locator('[data-task=docs]')).to_contain_text('第 2 页')
                if fail:
                    await expect(panel.locator('[data-task=notes]')).to_contain_text('已跳过')
                else:
                    await panel.locator('[data-task=docs] button').click()
                    await expect(panel.locator('[data-task=web]')).to_contain_text('流程路由示例')
                    await panel.locator('[data-task=docs] button').click()
                await expect(panel).to_contain_text('2 / 6')
            tokens = (27 if fail else 45) if mode=='multi' else ('未提供' if fail else 21)
            await expect(panel).to_contain_text(f'总用量：{tokens}')
            print(mode,'搜索超时' if fail else '正常', ' → '.join(model.calls), elapsed,'ms',tokens,'Token',
                  await transcript.locator('.sources').all_inner_texts())
            if mode=='multi':
                out = ROOT/'.superpowers'/'sdd'/'2026-12-18-agent-chat-steps'/f'stage09-{mode}-{fail}-{uuid4().hex[:8]}.png'
                await page.screenshot(path=out)
                print(out)
    before = list(model.calls)
    await page.reload()
    await expect(page.get_by_label('当前模式')).to_have_text('多智能体')
    await button('执行过程').click()
    await expect(panel.locator('[data-task=notes]')).to_contain_text('已跳过')
    assert model.calls == before and not errors, errors
    print('刷新未重发，失败任务和引用归属保持一致')
    await page.get_by_label('分支模式').select_option('single')
    await button('从此处分支').click()
    await expect(page.get_by_label('当前模式')).to_have_text('单智能体')
    await expect(transcript.locator('a[href$="#page=2"]')).to_have_count(1)
    await expect(panel.locator('[data-task]')).to_have_count(0)
    await page.reload()
    await expect(page.get_by_label('当前模式')).to_have_text('单智能体')
    await expect(transcript).to_contain_text('ORANGE-72')
    assert model.calls == before and not errors, errors
    print('切换为单智能体分支，保留可见资料引用，不复制旧子图执行记录、不重发')


def configure(app):
    app.state.provider = model
    app.state.search = model.search


if __name__=='__main__':
    model = Offline()
    asyncio.run(main(exercise,configure))
