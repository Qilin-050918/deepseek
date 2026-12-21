from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RunInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    parent_id: UUID | None = None
    continue_id: UUID | None = None
    regenerate_id: UUID | None = None
    text: str = Field(min_length=1, max_length=32000)
    models: list[str] = Field(min_length=1, max_length=2)
    compare_confirmed: bool = Field(default=False, strict=True)
    effort: str = 'auto'
    output: Literal['text', 'image'] = 'text'
    image_confirmed: bool = Field(default=False, strict=True)
    image_size: str | None = Field(default=None, pattern=r'^[1-9][0-9]{1,4}x[1-9][0-9]{1,4}$')
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)
    kb_id: UUID | None = None
    confirmed: Literal[True]
    vision_confirmed: bool = False

    @field_validator('text')
    @classmethod
    def check_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('请输入消息')
        return value


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    run_id: str
    seq: int
    candidate_id: str | None = None
    type: str
    data: dict
