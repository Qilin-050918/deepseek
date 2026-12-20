from uuid import uuid4

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Conversation(Base):
    __tablename__ = 'conversations'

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
