"""RECLAIM: every Indian city and town (GeoNames) in the place list.

Revision ID: 20261224_reclaim_india_places
Revises: 20261223_reclaim_map_remove
"""
import sqlalchemy as sa
from alembic import op

revision = '20261224_reclaim_india_places'
down_revision = '20261223_reclaim_map_remove'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('reclaim_settings', sa.Column('places_version', sa.Integer, nullable=False, server_default='0'))
    op.add_column('reclaim_cities', sa.Column('geonames_id', sa.Integer, nullable=True))
    op.create_index('uq_reclaim_city_geonames', 'reclaim_cities', ['company_id', 'geonames_id'], unique=True, postgresql_where=sa.text('geonames_id IS NOT NULL'))
    op.create_index('ix_reclaim_cities_state', 'reclaim_cities', ['company_id', 'state'])


def downgrade():
    op.drop_index('ix_reclaim_cities_state', 'reclaim_cities')
    op.drop_index('uq_reclaim_city_geonames', 'reclaim_cities')
    op.drop_column('reclaim_cities', 'geonames_id')
    op.drop_column('reclaim_settings', 'places_version')
