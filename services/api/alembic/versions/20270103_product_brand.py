"""Products: brand name.

Revision ID: 20270103_product_brand
Revises: 20270102_market_territories
"""
import sqlalchemy as sa
from alembic import op

revision = '20270103_product_brand'
down_revision = '20270102_market_territories'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('products', sa.Column('brand', sa.String(100), nullable=False, server_default=''))


def downgrade():
    op.drop_column('products', 'brand')
