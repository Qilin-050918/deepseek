"""消息版本、运行组、候选、可见事件及引用，仅新增表。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import LONGTEXT

revision = '0003_runs'
down_revision = '0002_chats'
options = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4')


def primary():
    return sa.Column('id', sa.String(36), primary_key=True)


def link(name, table, *, key=False):
    return sa.Column(name, sa.String(36), sa.ForeignKey(table + '.id', ondelete='CASCADE'),
                     primary_key=key, nullable=False)


def upgrade() -> None:
    op.create_table('runs', primary(), link('chat_id', 'conversations'),
                    sa.Column('user_id', sa.String(36), nullable=False),
                    sa.Column('request_id', sa.String(36), nullable=False),
                    sa.Column('body', sa.JSON, nullable=False),
                    sa.Column('status', sa.String(16), nullable=False),
                    sa.Column('seq', sa.Integer, nullable=False),
                    sa.Column('created_at', sa.DateTime, nullable=False),
                    sa.UniqueConstraint('user_id', 'chat_id', 'request_id', name='uq_run_request'),
                    **options)
    op.create_index('ix_chat_status', 'runs', ['chat_id', 'status'])
    op.create_table('messages', primary(), link('chat_id', 'conversations'), link('run_id', 'runs'),
                    sa.Column('role', sa.String(16), nullable=False), **options)
    op.create_table('message_versions', primary(), link('message_id', 'messages'),
                    sa.Column('parent_id', sa.String(36)), sa.Column('text', LONGTEXT, nullable=False),
                    sa.Column('status', sa.String(16), nullable=False), **options)
    op.create_table('candidates', primary(), link('run_id', 'runs'),
                    sa.Column('alias', sa.String(128), nullable=False),
                    sa.Column('effort', sa.String(16), nullable=False),
                    sa.Column('version_id', sa.String(36), nullable=False), **options)
    op.create_table('run_events', link('run_id', 'runs', key=True),
                    sa.Column('seq', sa.Integer, primary_key=True, autoincrement=False),
                    sa.Column('candidate_id', sa.String(36)),
                    sa.Column('type', sa.String(48), nullable=False),
                    sa.Column('data', sa.JSON, nullable=False), **options)
    op.create_table('citations', primary(), link('candidate_id', 'candidates'),
                    sa.Column('source', sa.JSON, nullable=False), **options)


def downgrade() -> None:
    for name in ('citations', 'run_events', 'candidates', 'message_versions', 'messages', 'runs'):
        op.drop_table(name)
