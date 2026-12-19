"""持久会话归属登录用户，临时会话不入此表。"""

from alembic import op
import sqlalchemy as sa

revision = '0002_chats'
down_revision = '0001_auth'


def upgrade() -> None:
    op.create_table(
        'conversations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('mode', sa.String(16), nullable=False),
        sa.Column('head_id', sa.String(36)),
        sa.Column('kb_id', sa.String(36)),
        mysql_engine='InnoDB', mysql_charset='utf8mb4',
    )


def downgrade() -> None:
    op.drop_table('conversations')
