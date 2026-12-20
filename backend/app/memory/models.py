from uuid import uuid4

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Summary(Base):
    __tablename__ = 'chat_summaries'
    chat_id: Mapped[str] = mapped_column(ForeignKey('conversations.id', ondelete='CASCADE'), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    covered: Mapped[int]
    text: Mapped[str] = mapped_column(Text)


class Memory(Base):
    __tablename__ = 'memories'
    __table_args__ = (Index('ix_memory_owner_pending', 'user_id', 'pending'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    text: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(default=1)
    pending: Mapped[bool] = mapped_column(default=True)
