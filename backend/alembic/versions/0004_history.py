"""保留已有会话，增加分类标志、分支来源及回收时间。"""
import sqlalchemy as sa
from alembic import op

revision = '0004_history'
down_revision = '0003_runs'


def upgrade():
    for name, size in [('title', 160), ('folder', 80), ('model_alias', 128), ('forked_from', 36)]:
        op.add_column('conversations', sa.Column(name, sa.String(size)))
    for name in ('pinned', 'favorite', 'archived'):
        op.add_column('conversations', sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.text('0')))
    op.add_column('conversations', sa.Column('deleted_at', sa.DateTime()))
    op.add_column('conversations', sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_chat_owner_time', 'conversations', ['user_id', 'deleted_at', 'created_at', 'id'])


def downgrade():
    op.drop_index('ix_chat_owner_time', table_name='conversations')
    for name in ('created_at', 'deleted_at', 'archived', 'favorite', 'pinned', 'forked_from',
                 'model_alias', 'folder', 'title'):
        op.drop_column('conversations', name)
