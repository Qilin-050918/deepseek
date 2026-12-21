from alembic import op
import sqlalchemy as sa

revision = '0011_preferences'
down_revision = '0010_feedback'


def upgrade():
    op.add_column('users', sa.Column('preferences', sa.JSON(), nullable=True))
    op.add_column('conversations', sa.Column('effort', sa.String(16), nullable=True))


def downgrade():
    op.drop_column('conversations', 'effort')
    op.drop_column('users', 'preferences')
