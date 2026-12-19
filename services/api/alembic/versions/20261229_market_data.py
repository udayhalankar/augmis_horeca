"""Market data: India Post offices (pincodes) shared by all companies, and each company's uploaded restaurant and hotel lists.

Revision ID: 20261229_market_data
Revises: 20261228_reclaim_care_person
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = '20261229_market_data'
down_revision = '20261228_reclaim_care_person'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ref_post_offices',
        sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column('pincode', sa.String(6), nullable=False),
        sa.Column('office_name', sa.String(150), nullable=False),
        sa.Column('office_type', sa.String(10), nullable=False, server_default=''),
        sa.Column('delivery', sa.String(20), nullable=False, server_default=''),
        sa.Column('division', sa.String(100), nullable=False, server_default=''),
        sa.Column('region', sa.String(100), nullable=False, server_default=''),
        sa.Column('circle', sa.String(100), nullable=False, server_default=''),
        sa.Column('district', sa.String(100), nullable=False, server_default=''),
        sa.Column('state', sa.String(100), nullable=False, server_default=''),
        sa.Column('latitude', sa.Float, nullable=True),
        sa.Column('longitude', sa.Float, nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('pincode', 'office_name', name='uq_ref_post_office'),
        sa.CheckConstraint("pincode ~ '^[1-9][0-9]{5}$'", name='ck_ref_post_office_pincode'))
    op.create_index('ix_ref_post_offices_pincode', 'ref_post_offices', ['pincode'])
    op.create_index('ix_ref_post_office_state_district', 'ref_post_offices', ['state', 'district'])
    op.create_table('market_outlets',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False),
        sa.Column('source_id', sa.String(40), nullable=False),
        sa.Column('name', sa.String(250), nullable=False),
        sa.Column('kind', sa.String(50), nullable=False, server_default=''),
        sa.Column('cuisines', sa.Text, nullable=False, server_default=''),
        sa.Column('diet', sa.String(100), nullable=False, server_default=''),
        sa.Column('locality', sa.String(150), nullable=False, server_default=''),
        sa.Column('city', sa.String(100), nullable=False, server_default=''),
        sa.Column('state', sa.String(100), nullable=False, server_default=''),
        sa.Column('pincode', sa.String(6), nullable=True),
        sa.Column('address', sa.Text, nullable=False, server_default=''),
        sa.Column('latitude', sa.Float, nullable=True),
        sa.Column('longitude', sa.Float, nullable=True),
        sa.Column('hours', sa.String(300), nullable=False, server_default=''),
        sa.Column('cost_for_two', sa.Integer, nullable=True),
        sa.Column('price_band', sa.SmallInteger, nullable=True),
        sa.Column('menu_items', sa.Text, nullable=False, server_default=''),
        sa.Column('url', sa.String(500), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('company_id', 'source_id', name='uq_market_outlet_source'))
    op.create_index('ix_market_outlets_company_id', 'market_outlets', ['company_id'])
    op.create_index('ix_market_outlet_city', 'market_outlets', ['company_id', 'city'])
    op.create_index('ix_market_outlet_pincode', 'market_outlets', ['company_id', 'pincode'])


def downgrade():
    op.drop_table('market_outlets')
    op.drop_table('ref_post_offices')
