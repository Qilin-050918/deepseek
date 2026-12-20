"""用户主动保存的记忆与待同步标记，独立于会话生命周期。"""
from alembic import op
import sqlalchemy as sa

revision = '0006_memories'
down_revision = '0005_summaries'


def upgrade():
    op.create_table('memories',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('text', sa.Text()),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('pending', sa.Boolean(), nullable=False),
        mysql_engine='InnoDB', mysql_charset='utf8mb4')
    op.create_index('ix_memory_owner_pending', 'memories', ['user_id', 'pending'])


def downgrade():
    op.drop_table('memories')
