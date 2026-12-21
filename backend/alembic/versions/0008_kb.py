"""知识库、索引生效版本、待回收版本。"""
from alembic import op
import sqlalchemy as sa

revision = '0008_kb'
down_revision = '0007_files'


def upgrade():
    op.create_table('knowledge_bases',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(100), nullable=False), mysql_engine='InnoDB', mysql_charset='utf8mb4')
    op.create_table('kb_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('kb_id', sa.String(36), sa.ForeignKey('knowledge_bases.id', ondelete='CASCADE'), nullable=False),
        sa.Column('file_id', sa.String(36), sa.ForeignKey('uploads.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('model', sa.String(128)), sa.Column('building', sa.String(128)),
        sa.UniqueConstraint('kb_id', 'file_id', name='uq_kb_file'), mysql_engine='InnoDB', mysql_charset='utf8mb4')
    op.create_table('kb_retired',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('doc_id', sa.String(36), nullable=False),
        sa.Column('model', sa.String(128), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), mysql_engine='InnoDB', mysql_charset='utf8mb4')


def downgrade():
    op.drop_table('kb_retired')
    op.drop_table('kb_documents')
    op.drop_table('knowledge_bases')
