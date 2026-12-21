"""Market places: do-not-contact list, email checks and hand-edited places.

Revision ID: 20270105_contact_blocks
Revises: 20270104_outlet_contacts
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from alembic import op

revision = '20270105_contact_blocks'
down_revision = '20270104_outlet_contacts'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('market_outlets', sa.Column('email_status', sa.String(20), nullable=False, server_default=''))
    op.add_column('market_outlets', sa.Column('email_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('market_outlets', sa.Column('manual_edit', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'market_contact_blocks',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
        sa.Column('channel', sa.String(10), nullable=False),
        sa.Column('value', sa.String(200), nullable=False),
        sa.Column('reason', sa.String(20), nullable=False),
        sa.Column('note', sa.String(300), nullable=False, server_default=''),
        sa.Column('source', sa.String(30), nullable=False, server_default=''),
        sa.Column('created_by_id', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('company_id', 'channel', 'value', name='uq_market_contact_block'),
    )


def downgrade():
    op.drop_table('market_contact_blocks')
    for name in ('manual_edit', 'email_checked_at', 'email_status'):
        op.drop_column('market_outlets', name)
