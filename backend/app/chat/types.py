from typing import Literal

from pydantic import BaseModel, ConfigDict


class NewChat(BaseModel):
    # 目前只支持普通单智能体会话，所有者由登录态确定。
    model_config = ConfigDict(extra='forbid')
    mode: Literal['single'] = 'single'


class Chat(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    mode: str
    temporary: bool = False
    head_id: str | None
    kb_id: str | None
