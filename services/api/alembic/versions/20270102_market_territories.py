"""Market territories: contiguous groups of pincodes per city, proposed from population.

Revision ID: 20270102_market_territories
Revises: 20270101_pincode_area_approx
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = '20270102_market_territories'
down_revision = '20270101_pincode_area_approx'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'market_territories',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
        sa.Column('city', sa.String(100), nullable=False),
        sa.Column('grade', sa.String(1), nullable=False),
        sa.Column('code', sa.String(20), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('population', sa.Integer, nullable=False, server_default='0'),
        sa.Column('outlets', sa.Integer, nullable=False, server_default='0'),
        sa.Column('pincode_count', sa.Integer, nullable=False, server_default='0'),
        sa.Column('area_km2', sa.Float, nullable=False, server_default='0'),
        sa.Column('latitude', sa.Float),
        sa.Column('longitude', sa.Float),
        sa.Column('colour', sa.SmallInteger, nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('company_id', 'code', name='uq_market_territory_code'),
        sa.CheckConstraint("grade in ('A','B','C')", name='ck_market_territory_grade'),
    )
    op.create_index('ix_market_territory_city', 'market_territories', ['company_id', 'city'])
    op.create_table(
        'market_territory_pincodes',
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), primary_key=True),
        sa.Column('pincode', sa.String(6), primary_key=True),
        sa.Column('territory_id', UUID(as_uuid=True), sa.ForeignKey('market_territories.id', ondelete='CASCADE'), nullable=False, index=True),
    )


def downgrade():
    op.drop_table('market_territory_pincodes')
    op.drop_index('ix_market_territory_city', 'market_territories')
    op.drop_table('market_territories')
