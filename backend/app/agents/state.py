from asyncio import Event
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.agents.search import Source

from app.agents.budget import Budget
from app.auth.types import Scope
from app.chat.models import Conversation
from app.providers.siliconflow import SiliconFlow
from app.providers.types import Message, ModelRoute
from app.runs.models import Run


@dataclass(frozen=True)
class AttachmentSource:
    file_id: str
    title: str
    locator: str
    kind: str


@dataclass
class TaskContext:
    scope: Scope
    chat: Conversation
    run: Run
    candidate_id: str
    budget: Budget
    cancelled: Event
    provider: SiliconFlow
    route: ModelRoute
    history: list[Message]
    search: Callable[[str], Awaitable[list[dict]]] | None = None
    sources: list[Source] = field(default_factory=list)
    temporary: bool = False
    sessions: object | None = None
    warning: str = ''
    version_ids: list[str] = field(default_factory=list)
    recall: Callable[..., Awaitable[list[str]]] | None = None
    retrieve: Callable | None = None
    documents: list = field(default_factory=list)
    valid_sources: Callable[..., Awaitable[bool]] | None = None
    materials: list[Message] = field(default_factory=list)
    attachments: list[AttachmentSource] = field(default_factory=list)
    report: Callable[[str, dict], None] | None = None
    usage: list[int | None] = field(default_factory=list)
    input_limit: int = 131072
    memories: set[tuple[str, int]] = field(default_factory=set)
    check_stop: Callable[[], Awaitable[bool]] | None = None

    async def stopped(self) -> bool:
        if not self.cancelled.is_set() and self.check_stop and await self.check_stop():
            self.cancelled.set()
        return self.cancelled.is_set()
