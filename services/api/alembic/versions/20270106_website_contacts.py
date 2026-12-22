"""Market places: contact details read from each place's own website.

Revision ID: 20270106_website_contacts
Revises: 20270105_contact_blocks
"""
import sqlalchemy as sa
from alembic import op

revision = '20270106_website_contacts'
down_revision = '20270105_contact_blocks'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('market_outlets', sa.Column('website_status', sa.String(20), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('website_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('market_outlets', sa.Column('contacts_from', sa.String(40), nullable=False, server_default=''))


def downgrade():
    op.drop_column('market_outlets', 'contacts_from')
    op.drop_column('market_outlets', 'website_checked_at')
    op.drop_column('market_outlets', 'website_status')
