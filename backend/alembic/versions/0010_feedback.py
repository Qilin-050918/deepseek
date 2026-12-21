from alembic import op
import sqlalchemy as sa

revision = '0010_feedback'
down_revision = '0009_images'


def upgrade():
    op.create_table('feedback',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('version_id', sa.String(36), sa.ForeignKey('message_versions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('reaction', sa.String(4)),
        sa.Column('favorite', sa.Boolean(), nullable=False, server_default='0'),
        mysql_engine='InnoDB', mysql_charset='utf8mb4')


def downgrade():
    op.drop_table('feedback')
