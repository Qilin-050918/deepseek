"""用户名唯一，允许每个用户保留多个可单独撤销的登录会话。"""

from alembic import op
import sqlalchemy as sa

revision = '0001_auth'
down_revision = None


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('username', sa.String(32), nullable=False, unique=True),
        sa.Column('password_hash', sa.String(255), nullable=False),
        mysql_engine='InnoDB', mysql_charset='utf8mb4',
    )
    op.create_table(
        'login_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.Column('revoked', sa.Boolean(), nullable=False),
        mysql_engine='InnoDB', mysql_charset='utf8mb4',
    )


def downgrade() -> None:
    op.drop_table('login_sessions')
    op.drop_table('users')
