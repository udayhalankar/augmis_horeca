"""RECLAIM Home updates: when each person last saw them, so newer ones are marked new."""
from alembic import op
import sqlalchemy as sa
revision='20261219_reclaim_updates_seen'
down_revision='20261218_reclaim_completion'
branch_labels=depends_on=None


def upgrade(): op.add_column('reclaim_members',sa.Column('updates_seen_at',sa.DateTime(timezone=True),nullable=True))


def downgrade(): op.drop_column('reclaim_members','updates_seen_at')
