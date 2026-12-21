from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Upload(Base):
    __tablename__ = 'uploads'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    name: Mapped[str] = mapped_column(String(240))
    backend: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(32), unique=True)
    size: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(String(200))
    # 首次发送时限定作用域；跨会话只能通过显式分支复制引用。
    chat_id: Mapped[str | None] = mapped_column(String(36))
    bound: Mapped[bool]


class Attachment(Base):
    __tablename__ = 'attachments'
    file_id: Mapped[str] = mapped_column(ForeignKey('uploads.id', ondelete='CASCADE'), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey('message_versions.id', ondelete='CASCADE'), primary_key=True)
