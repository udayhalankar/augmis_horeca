"""Market places: phone, email and website.

Revision ID: 20270104_outlet_contacts
Revises: 20270103_product_brand
"""
import sqlalchemy as sa
from alembic import op

revision = '20270104_outlet_contacts'
down_revision = '20270103_product_brand'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('market_outlets', sa.Column('phone', sa.String(100), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('email', sa.String(200), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('website', sa.String(500), nullable=False, server_default=''))


def downgrade():
    for name in ('website', 'email', 'phone'):
        op.drop_column('market_outlets', name)
