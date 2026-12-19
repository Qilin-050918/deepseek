from uuid import uuid4

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Conversation(Base):
    __tablename__ = 'conversations'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    mode: Mapped[str] = mapped_column(String(16), default='single')
    head_id: Mapped[str | None] = mapped_column(String(36))
    kb_id: Mapped[str | None] = mapped_column(String(36))
