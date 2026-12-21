"""仅保存普通会话的作品；每次运行最多一张。"""
from alembic import op
import sqlalchemy as sa

revision = '0009_images'
down_revision = '0008_kb'


def upgrade():
    op.create_table('artworks',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('run_id', sa.String(36), nullable=False, unique=True),
        sa.Column('key', sa.String(32), nullable=False, unique=True),
        sa.Column('backend', sa.String(16), nullable=False),
        sa.Column('mime', sa.String(32), nullable=False),
        sa.Column('model', sa.String(128), nullable=False),
        sa.Column('simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        mysql_engine='InnoDB', mysql_charset='utf8mb4')
    op.create_index('ix_artworks_created_at', 'artworks', ['created_at'])


def downgrade():
    op.drop_table('artworks')
