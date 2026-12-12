"""RECLAIM: updates opened from Home are not shown again."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261221_reclaim_deposit_opened'
down_revision='20261220_reclaim_phone_history'
branch_labels=depends_on=None


def upgrade():
    op.add_column('reclaim_members',sa.Column('updates_opened',JSONB,nullable=False,server_default='[]'))


def downgrade():
    op.drop_column('reclaim_members','updates_opened')
