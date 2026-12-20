from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator


class Message(TypedDict):
    role: Literal['system', 'user', 'assistant']
    content: str


class ModelChunk(BaseModel):
    text: str
    usage: dict[str, int] | None = None


class ModelSpec(BaseModel):
    """受信任的本地配置；不直接序列化给浏览器。"""

    model_config = ConfigDict(extra='forbid', frozen=True)
    alias: str = Field(pattern=r'^[a-z0-9][a-z0-9._-]*$')
    label: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    verified: bool = False
    context_window: PositiveInt = 131072
    reserved_tokens: PositiveInt = 8192
    tools: bool = False
    tools_with_thinking: bool = False
    thinking: Literal['none', 'binary', 'budget'] = 'none'
    budgets: dict[Literal['low', 'medium', 'high'], PositiveInt] = Field(default_factory=dict)

    @model_validator(mode='after')
    def check_budgets(self):
        if (self.thinking == 'budget') != bool(self.budgets):
            raise ValueError('仅预算型模型需要配置经过验证的档位')
        levels = [self.budgets[level] for level in self.efforts if level in self.budgets]
        if levels != sorted(set(levels)):
            raise ValueError('思考预算必须按档位递增')
        return self

    @property
    def efforts(self) -> tuple[str, ...]:
        if self.thinking == 'none':
            return ('auto',)
        if self.thinking == 'binary':
            return ('auto', 'off', 'on')
        return ('auto', 'off', *(k for k in ('low', 'medium', 'high') if k in self.budgets))

    def native_params(self, effort: str) -> dict[str, bool | int]:
        if effort not in self.efforts:
            raise ValueError('该模型不支持所选思考强度')
        if effort == 'auto':
            return {}
        if effort in ('off', 'on'):
            return {'enable_thinking': effort == 'on'}
        return {'enable_thinking': True, 'thinking_budget': self.budgets[effort]}


class ModelSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    alias: str
    effort: str = 'auto'
    needs_tools: bool = False
    text: str = Field(default='', max_length=32000)


class ModelRoute(BaseModel):
    alias: str
    router_alias: str
    use_tools: bool = False
    router: str
    router_params: dict[str, bool | int]
    answer: str
    effort: str
    params: dict[str, bool | int] = Field(default_factory=dict)


class ModelInfo(BaseModel):
    alias: str
    label: str
    enabled: bool
    reason: str | None
    tools: bool
    efforts: tuple[str, ...] = ('auto',)
