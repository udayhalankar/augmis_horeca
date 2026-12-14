"""RECLAIM: map reference for suggested places; requesters can remove cancelled requests from their list.

Revision ID: 20261223_reclaim_map_remove
Revises: 20261222_reclaim_places_reviews
"""
import sqlalchemy as sa
from alembic import op

revision = '20261223_reclaim_map_remove'
down_revision = '20261222_reclaim_places_reviews'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('reclaim_cities', sa.Column('map_ref', sa.String(40), nullable=False, server_default=''))
    op.add_column('reclaim_cases', sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column('reclaim_cases', 'removed_at')
    op.drop_column('reclaim_cities', 'map_ref')
