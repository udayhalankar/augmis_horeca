"""Market places: official star classification (Ministry of Tourism / HRACC), e.g. 5-Star Deluxe, 4-Star, 3-Star.

Revision ID: 20270108_outlet_star_class
Revises: 20270107_supplier_lead_details
"""
import sqlalchemy as sa
from alembic import op

revision = '20270108_outlet_star_class'
down_revision = '20270107_supplier_lead_details'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('market_outlets', sa.Column('star_class', sa.String(40), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('star_rank', sa.SmallInteger(), nullable=False, server_default='0'))
    op.create_index('ix_market_outlets_star_rank', 'market_outlets', ['company_id', 'star_rank'])


def downgrade():
    op.drop_index('ix_market_outlets_star_rank', 'market_outlets')
    op.drop_column('market_outlets', 'star_rank')
    op.drop_column('market_outlets', 'star_class')
