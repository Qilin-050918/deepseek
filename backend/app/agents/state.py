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
    recall: Callable[[str], Awaitable[list[str]]] | None = None
    retrieve: Callable | None = None
    documents: list = field(default_factory=list)
    valid_sources: Callable[[], Awaitable[bool]] | None = None
