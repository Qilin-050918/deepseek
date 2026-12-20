"""按会话缓存一份有覆盖范围和版本指纹的早期摘要。"""
from alembic import op
import sqlalchemy as sa

revision = '0005_summaries'
down_revision = '0004_history'


def upgrade():
    op.create_table('chat_summaries',
        sa.Column('chat_id', sa.String(36), sa.ForeignKey('conversations.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('covered', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        mysql_engine='InnoDB', mysql_charset='utf8mb4')


def downgrade():
    op.drop_table('chat_summaries')
