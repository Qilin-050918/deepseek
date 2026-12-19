from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints


@dataclass(frozen=True)
class Scope:
    user_id: str
    session_id: str


class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=32)]
    password: SecretStr = Field(min_length=8, max_length=128)


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    username: str
