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
