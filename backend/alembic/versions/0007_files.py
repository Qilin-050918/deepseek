"""原件与消息版本多对多；临时对话不写这些表。"""
from alembic import op
import sqlalchemy as sa

revision = '0007_files'
down_revision = '0006_memories'


def upgrade():
    op.create_table('uploads',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(240), nullable=False),
        sa.Column('backend', sa.String(16), nullable=False),
        sa.Column('key', sa.String(32), nullable=False, unique=True),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('error', sa.String(200)),
        sa.Column('chat_id', sa.String(36)),
        sa.Column('bound', sa.Boolean(), nullable=False), mysql_engine='InnoDB', mysql_charset='utf8mb4')
    op.create_index('ix_uploads_created_at', 'uploads', ['created_at'])
    op.create_table('attachments',
        sa.Column('file_id', sa.String(36), sa.ForeignKey('uploads.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('version_id', sa.String(36), sa.ForeignKey('message_versions.id', ondelete='CASCADE'), primary_key=True),
        mysql_engine='InnoDB', mysql_charset='utf8mb4')


def downgrade():
    op.drop_table('attachments')
    op.drop_table('uploads')
