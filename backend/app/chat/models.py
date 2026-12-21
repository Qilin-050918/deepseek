from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Conversation(Base):
    __tablename__ = 'conversations'
    __table_args__ = (Index('ix_chat_owner_time', 'user_id', 'deleted_at', 'created_at', 'id'),)

    title: Mapped[str | None] = mapped_column(String(160))
    folder: Mapped[str | None] = mapped_column(String(80))
    effort: Mapped[str | None] = mapped_column(String(16))
    model_alias: Mapped[str | None] = mapped_column(String(128))
    forked_from: Mapped[str | None] = mapped_column(String(36))
    pinned: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)
    favorite: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)
    archived: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                  default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    mode: Mapped[str] = mapped_column(String(16), default='single')
    head_id: Mapped[str | None] = mapped_column(String(36))
    kb_id: Mapped[str | None] = mapped_column(String(36))


class Message(Base):
    __tablename__ = 'messages'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    chat_id: Mapped[str] = mapped_column(ForeignKey('conversations.id', ondelete='CASCADE'))
    run_id: Mapped[str] = mapped_column(ForeignKey('runs.id', ondelete='CASCADE'))
    role: Mapped[str] = mapped_column(String(16))


class MessageVersion(Base):
    __tablename__ = 'message_versions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    message_id: Mapped[str] = mapped_column(ForeignKey('messages.id', ondelete='CASCADE'))
    parent_id: Mapped[str | None] = mapped_column(String(36))
    text: Mapped[str] = mapped_column(LONGTEXT)
    status: Mapped[str] = mapped_column(String(16))


class Feedback(Base):
    __tablename__ = 'feedback'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey('message_versions.id', ondelete='CASCADE'), primary_key=True)
    reaction: Mapped[str | None] = mapped_column(String(4))
    favorite: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)
