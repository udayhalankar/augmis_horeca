"""Distinguish automatic clock events from authenticated human actions."""
from alembic import op
import sqlalchemy as sa

revision='20261125_auction_actors'
down_revision='20261125_auction_bidding'
branch_labels=depends_on=None


def upgrade():
    op.alter_column('sourcing_auction_events','actor_id',existing_type=sa.UUID(),nullable=True)


def downgrade():
    op.alter_column('sourcing_auction_events','actor_id',existing_type=sa.UUID(),nullable=False)
