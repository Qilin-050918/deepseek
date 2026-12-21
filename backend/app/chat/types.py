from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class NewChat(BaseModel):
    # 所有者由登录态确定，临时会话使用独立内存仓库。
    temporary: bool = False
    model_config = ConfigDict(extra='forbid')
    mode: Literal['single', 'multi'] = 'single'


class Chat(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    mode: str
    temporary: bool = False
    head_id: str | None
    kb_id: str | None


class Fork(BaseModel):
    at_id: UUID
    edit: bool = False
    mode: Literal['single', 'multi'] = 'single'


class Selection(BaseModel):
    version_id: UUID


class Removal(BaseModel):
    at_id: UUID
    expected: list[UUID] | None = None
