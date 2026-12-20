"""单智能体离线测试：只替换外部模型，不连接数据库或调用真实服务。"""
import asyncio
from uuid import uuid4

import pytest

from app.auth.types import Scope
from app.chat.models import Conversation
from app.providers.catalog import Catalog
from app.providers.types import ModelChunk, ModelSpec
from app.runs.models import Run
from app.runs.types import RunInput

pytestmark = pytest.mark.asyncio


class DirectModel:
    async def decide(self, route, messages, tools, *, confirmed):
        return None  # 未请求任何工具，进入最终回答节点。

    async def generate(self, route, messages, *, confirmed):
        yield ModelChunk(text='你')
        yield ModelChunk(text='好')


def scenario(model, text='你好'):
    from app.agents.budget import Budget
    from app.agents.state import TaskContext

    body = RunInput(request_id=uuid4(), text=text, models=['local'], confirmed=True)
    scope = Scope(user_id='user', session_id='session')
    chat = Conversation(id='chat', user_id=scope.user_id, mode='single')
    run = Run(id='run', chat_id=chat.id, user_id=scope.user_id, request_id=str(body.request_id),
              body=body.model_dump(mode='json'), status='running', seq=0)
    catalog = Catalog([ModelSpec(alias='local', label='离线', model_id='local/test',
                                 verified=True, tools=True)], configured=True)
    ctx = TaskContext(scope, chat, run, 'candidate', Budget(), asyncio.Event(),
                      provider=model, route=catalog.resolve('local', 'auto', True), history=[])
    return ctx, body


async def collect(ctx, body):
    from app.agents.single import run_single
    return [event async for event in run_single(ctx, body)]


async def test_t08_01():
    """直答必须经过决策节点，不执行工具，且不丢失或重复正文分片。"""
    ctx, body = scenario(DirectModel())
    events = await collect(ctx, body)
    assert [e.data['node'] for e in events if e.type == 'node.started'] == ['decide', 'answer']
    assert ctx.budget.tools == 0
    assert not any(e.type.startswith('tool.') for e in events)
    assert ''.join(e.data['text'] for e in events if e.type == 'answer.delta') == '你好'


class ScriptedModel(DirectModel):
    def __init__(self, *decisions):
        self.decisions = iter(decisions)
        self.inputs = []
        self.offered = []

    async def decide(self, route, messages, tools, *, confirmed):
        self.inputs.append(messages)
        self.offered.append([t.name for t in tools])
        return next(self.decisions, None)


def request_tool(name='lookup', **args):
    from langchain.messages import AIMessage
    return AIMessage(content='内部记录', tool_calls=[{'id': 't', 'name': name, 'args': args}])


def lookup_tool(ctx):
    from langchain.tools import tool

    @tool
    async def lookup() -> str:
        """读取一条固定记录。"""
        return '记录编号 123'

    return [lookup]


async def test_t08_02(monkeypatch):
    model = ScriptedModel(request_tool())
    ctx, body = scenario(model)
    monkeypatch.setattr('app.agents.tools.allowed', lookup_tool)
    events = await collect(ctx, body)
    assert [e.data['node'] for e in events if e.type == 'node.started'] == ['decide', 'tool', 'decide', 'answer']
    assert '记录编号 123' in model.inputs[1][-1]['content']


async def test_t08_03(monkeypatch):
    monkeypatch.setattr('app.agents.tools.allowed', lookup_tool)
    ctx, body = scenario(ScriptedModel(request_tool('private_action')))
    events = await collect(ctx, body)
    assert ctx.budget.tools == 0 and not any(e.type == 'tool.started' for e in events)
    assert any(e.type == 'tool.failed' and '未授权' in e.data['message'] for e in events)


async def test_t08_04(monkeypatch):
    monkeypatch.setattr('app.agents.tools.allowed', lookup_tool)
    model = ScriptedModel(*(request_tool() for _ in range(7)))
    ctx, body = scenario(model)
    events = await collect(ctx, body)
    assert sum(e.type == 'tool.completed' for e in events) == ctx.budget.tools == 6
    assert len(model.inputs) == 7
    assert any(e.type == 'answer.delta' and '工具次数上限' in e.data['text'] for e in events)


async def test_t08_05():
    from langchain.messages import AIMessage
    invalid = AIMessage(content='', invalid_tool_calls=[{'name': 'lookup', 'id': 't', 'args': '{'}])
    model = ScriptedModel(*([invalid] * 13))
    ctx, body = scenario(model)
    events = await collect(ctx, body)
    assert len(model.inputs) == ctx.budget.generations == 12
    assert any(e.type == 'answer.delta' and '生成次数上限' in e.data['text'] for e in events)


async def test_t08_06(monkeypatch):
    from langchain.tools import tool
    model = ScriptedModel(request_tool())
    ctx, body = scenario(model)

    @tool
    async def lookup() -> str:
        """模拟工具完成时用户点击停止。"""
        ctx.cancelled.set()
        return '已完成'

    monkeypatch.setattr('app.agents.tools.allowed', lambda _: [lookup])
    events = await collect(ctx, body)
    assert ctx.cancelled.is_set() and len(model.inputs) == 1
    assert not any(e.type == 'answer.delta' for e in events)


async def test_t08_07():
    from langchain.messages import AIMessage
    model = ScriptedModel(AIMessage(content='隐私哨兵', additional_kwargs={'reasoning_content': '思考哨兵'}))
    ctx, body = scenario(model)
    ctx.history = [{'role': 'system', 'content': '系统哨兵'}]
    events = await collect(ctx, body)
    assert '哨兵' not in ''.join(e.model_dump_json() for e in events)
    assert ''.join(e.data['text'] for e in events if e.type == 'answer.delta') == '你好'


async def test_auto_preview_explains_fallback():
    from types import SimpleNamespace
    from app.providers.routes import resolve
    from app.providers.types import ModelSelection

    catalog = Catalog([ModelSpec(alias='binary', label='二态', model_id='one', verified=True,
                                 thinking='binary', tools=True),
                       ModelSpec(alias='router', label='工具', model_id='two', verified=True, tools=True)],
                      configured=True)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(catalog=catalog)))
    preview = await resolve(request, Scope('user', 'session'), ModelSelection(alias='binary'))
    actual = catalog.for_chat('binary', 'auto', text='分析北京天气')
    assert preview['router'] == 'binary' and preview['alternate_router'] == actual.router_alias == 'router'


async def test_router_and_answer_usage(monkeypatch):
    from langchain.messages import AIMessage, AIMessageChunk
    from pydantic import SecretStr
    from app.providers import siliconflow

    calls = []

    class OfflineChat:
        def __init__(self, **kwargs):
            calls.append(kwargs['model'])

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            return AIMessage(content='不展示', usage_metadata={'input_tokens': 2, 'output_tokens': 1, 'total_tokens': 3})

        async def astream(self, messages):
            yield AIMessageChunk(content='你好', usage_metadata={'input_tokens': 3, 'output_tokens': 2, 'total_tokens': 5})

    monkeypatch.setattr(siliconflow, 'ChatOpenAI', OfflineChat)
    monkeypatch.setattr('app.agents.tools.allowed', lookup_tool)
    catalog = Catalog([ModelSpec(alias='local', label='回答', model_id='answer', verified=True),
                       ModelSpec(alias='other', label='工具', model_id='router', tools=True, verified=True)],
                      configured=True)
    ctx, body = scenario(siliconflow.SiliconFlow(SecretStr('offline'), catalog))
    ctx.route = catalog.for_chat('local', 'auto', text=body.text)
    with pytest.raises(PermissionError):
        await ctx.provider.decide(ctx.route, [], [], confirmed=False)
    events = await collect(ctx, body)
    assert calls == ['router', 'answer']
    assert [e.data['total_tokens'] for e in events if e.type == 'usage'] == [8]
    assert ''.join(e.data['text'] for e in events if e.type == 'answer.delta') == '你好'
