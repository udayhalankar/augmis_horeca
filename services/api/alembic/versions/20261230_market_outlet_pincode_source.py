"""Market outlets: where each pincode came from (the uploaded file, the address text, or nearby places) and how sure we are.

Revision ID: 20261230_market_pincode_source
Revises: 20261229_market_data
"""
import sqlalchemy as sa
from alembic import op

revision = '20261230_market_pincode_source'
down_revision = '20261229_market_data'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('market_outlets', sa.Column('pincode_source', sa.String(10), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('pincode_confidence', sa.SmallInteger, nullable=True))
    op.execute("UPDATE market_outlets SET pincode_source = 'file' WHERE pincode IS NOT NULL")
    op.create_check_constraint('ck_market_outlet_pincode_source', 'market_outlets', "pincode_source IN ('', 'file', 'address', 'nearby')")


def downgrade():
    op.drop_constraint('ck_market_outlet_pincode_source', 'market_outlets', type_='check')
    op.drop_column('market_outlets', 'pincode_confidence')
    op.drop_column('market_outlets', 'pincode_source')
