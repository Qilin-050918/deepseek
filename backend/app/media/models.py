from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Artwork(Base):
    """普通作品属于本人，独立于聊天历史。临时作品只存在临时会话中。"""
    __tablename__ = 'artworks'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    run_id: Mapped[str] = mapped_column(String(36), unique=True)
    key: Mapped[str] = mapped_column(String(32), unique=True)
    backend: Mapped[str] = mapped_column(String(16))
    mime: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    simulated: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
