"""Pincode areas: boundary, population, area and bordering pincodes for every Indian pincode (shared reference data).

Revision ID: 20261231_pincode_areas
Revises: 20261230_market_pincode_source
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '20261231_pincode_areas'
down_revision = '20261230_market_pincode_source'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ref_pincode_areas',
        sa.Column('pincode', sa.String(6), primary_key=True),
        sa.Column('offices', JSONB, nullable=False, server_default='[]'),
        sa.Column('district', sa.String(100), nullable=False, server_default=''),
        sa.Column('state', sa.String(100), nullable=False, server_default=''),
        sa.Column('population', sa.Integer, nullable=False, server_default='0'),
        sa.Column('population_year', sa.SmallInteger, nullable=False),
        sa.Column('area_km2', sa.Float, nullable=False, server_default='0'),
        sa.Column('latitude', sa.Float, nullable=False),
        sa.Column('longitude', sa.Float, nullable=False),
        sa.Column('neighbours', JSONB, nullable=False, server_default='[]'),
        sa.Column('boundary', JSONB, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("pincode ~ '^[1-9][0-9]{5}$'", name='ck_ref_pincode_area_pincode'),
        sa.CheckConstraint('population >= 0', name='ck_ref_pincode_area_population'))
    op.create_index('ix_ref_pincode_area_state_district', 'ref_pincode_areas', ['state', 'district'])


def downgrade():
    op.drop_table('ref_pincode_areas')
