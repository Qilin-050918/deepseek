from pydantic import BaseModel, ConfigDict, Field


class ModelSpec(BaseModel):
    """受信任的本地配置；不直接序列化给浏览器。"""

    model_config = ConfigDict(extra='forbid', frozen=True)
    alias: str = Field(pattern=r'^[a-z0-9][a-z0-9._-]*$')
    label: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    verified: bool = False
    tools: bool = False


class ModelRoute(BaseModel):
    alias: str
    router: str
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
