from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.runs.models import new_id


class Library(Base):
    __tablename__ = 'knowledge_bases'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    name: Mapped[str] = mapped_column(String(100))


class Document(Base):
    __tablename__ = 'kb_documents'
    __table_args__ = (UniqueConstraint('kb_id', 'file_id', name='uq_kb_file'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kb_id: Mapped[str] = mapped_column(ForeignKey('knowledge_bases.id', ondelete='CASCADE'))
    file_id: Mapped[str] = mapped_column(ForeignKey('uploads.id', ondelete='CASCADE'))
    status: Mapped[str] = mapped_column(String(16))
    # status 描述最近一次构建；version=0 表示还没有任何完整的索引。
    version: Mapped[int] = mapped_column(default=0)
    model: Mapped[str | None] = mapped_column(String(128))
    building: Mapped[str | None] = mapped_column(String(128))


class Retired(Base):
    """只保存清理所需的键。即使 Chroma 离线也可立即撤销业务授权。"""
    __tablename__ = 'kb_retired'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    doc_id: Mapped[str] = mapped_column(String(36))
    model: Mapped[str] = mapped_column(String(128))
    version: Mapped[int]
