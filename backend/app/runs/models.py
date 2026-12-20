from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def new_id() -> str:
    return str(uuid4())


class Run(Base):
    __tablename__ = 'runs'
    __table_args__ = (
        UniqueConstraint('user_id', 'chat_id', 'request_id', name='uq_run_request'),
        Index('ix_chat_status', 'chat_id', 'status'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    chat_id: Mapped[str] = mapped_column(ForeignKey('conversations.id', ondelete='CASCADE'))
    user_id: Mapped[str] = mapped_column(String(36))
    request_id: Mapped[str] = mapped_column(String(36))
    body: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default='running')
    seq: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Candidate(Base):
    __tablename__ = 'candidates'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey('runs.id', ondelete='CASCADE'))
    alias: Mapped[str] = mapped_column(String(128))
    effort: Mapped[str] = mapped_column(String(16))
    version_id: Mapped[str] = mapped_column(String(36))


class RunEvent(Base):
    __tablename__ = 'run_events'
    run_id: Mapped[str] = mapped_column(ForeignKey('runs.id', ondelete='CASCADE'), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[str | None] = mapped_column(String(36))
    type: Mapped[str] = mapped_column(String(48))
    data: Mapped[dict] = mapped_column(JSON)


class Citation(Base):
    __tablename__ = 'citations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(ForeignKey('candidates.id', ondelete='CASCADE'))
    source: Mapped[dict] = mapped_column(JSON)
