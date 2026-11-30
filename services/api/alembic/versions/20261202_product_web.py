"""Storefront merchandising on the product master: URL key, visibility, extra categories, related items, specs, variant options."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261202_product_web'
down_revision='20261201_store_config'
branch_labels=depends_on=None


def upgrade():
    for table in ('products','product_families'):
        op.add_column(table,sa.Column('web',JSONB(),nullable=False,server_default='{}'))
    op.execute("CREATE INDEX ix_products_web_url_key ON products (company_id, (web->>'url_key'))")
    op.execute("CREATE INDEX ix_product_families_web_url_key ON product_families (company_id, (web->>'url_key'))")


def downgrade():
    op.execute('DROP INDEX IF EXISTS ix_product_families_web_url_key')
    op.execute('DROP INDEX IF EXISTS ix_products_web_url_key')
    for table in ('products','product_families'):
        op.drop_column(table,'web')
