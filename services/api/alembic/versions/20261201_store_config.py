"""Configurable storefront: branding, homepage, catalogue, checkout, features, contact, policies and SEO."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261201_store_config'
down_revision='20261130_marketplace'
branch_labels=depends_on=None


def upgrade():
    op.add_column('commerce_stores',sa.Column('config',JSONB(),nullable=False,server_default='{}'))


def downgrade():
    op.drop_column('commerce_stores','config')
