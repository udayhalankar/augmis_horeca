"""Supplier leads: contact people, address, year established and the products listed on the supplier's site.

Revision ID: 20270107_supplier_lead_details
Revises: 20270106_website_contacts
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = '20270107_supplier_lead_details'
down_revision = '20270106_website_contacts'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('supplier_leads', sa.Column('contact_persons', JSONB, nullable=False, server_default='[]'))
    op.add_column('supplier_leads', sa.Column('address', sa.String(500), nullable=False, server_default=''))
    op.add_column('supplier_leads', sa.Column('pincode', sa.String(6), nullable=False, server_default=''))
    op.add_column('supplier_leads', sa.Column('year_established', sa.String(10), nullable=False, server_default=''))
    op.add_column('supplier_leads', sa.Column('products', JSONB, nullable=False, server_default='[]'))


def downgrade():
    for column in ('products', 'year_established', 'pincode', 'address', 'contact_persons'):
        op.drop_column('supplier_leads', column)
