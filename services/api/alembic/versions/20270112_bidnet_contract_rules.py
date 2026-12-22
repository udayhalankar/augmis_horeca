"""BIDNET, third step (contract rules agreed with the business, live-room additions):

- bidnet_settings.contract: contract rules (allowed quantity change %, cap on extra items % of the award).
- bidnet_supplier_documents: compliance documents a supplier uploads from BIDNET (for example from the bidding room).
  They count towards the compliance gate only after a buyer verifies them.
- bidnet_sign_codes.channel: the signing code goes by email or SMS.

Revision ID: 20270112_bidnet_contract_rules
Revises: 20270111_bidnet_ariba
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = '20270112_bidnet_contract_rules'
down_revision = '20270111_bidnet_ariba'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bidnet_settings', sa.Column('contract', JSONB, nullable=False, server_default='{}'))
    op.add_column('bidnet_sign_codes', sa.Column('channel', sa.String(10), nullable=False, server_default='email'))
    # Extra items go to the supplier for a quote before approval.
    op.drop_constraint('ck_bidnet_contract_status', 'bidnet_contracts', type_='check')
    op.create_check_constraint('ck_bidnet_contract_status', 'bidnet_contracts', "status IN ('draft','extras_quote','extras_quoted','pending_approval','changes_requested','rejected','approved','sent','accepted','declined')")

    op.create_table('bidnet_supplier_documents',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('supplier_id', UUID(as_uuid=True), sa.ForeignKey('suppliers.id'), nullable=False, index=True),
        sa.Column('auction_id', UUID(as_uuid=True), sa.ForeignKey('sourcing_auctions.id'), nullable=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('file', JSONB, nullable=False),
        sa.Column('expires_on', sa.Date, nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('uploaded_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('reviewed_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_note', sa.Text, nullable=False, server_default=''),
        sa.Column('version', sa.Integer, nullable=False),
        sa.CheckConstraint("kind IN ('gst','registration','pan','compliance','certificate')", name='ck_bidnet_supplier_doc_kind'),
        sa.CheckConstraint("status IN ('pending','verified','rejected','superseded')", name='ck_bidnet_supplier_doc_status'))
    op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON bidnet_supplier_documents FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON bidnet_supplier_documents FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')


def downgrade():
    op.drop_table('bidnet_supplier_documents')
    op.drop_column('bidnet_sign_codes', 'channel')
    op.drop_constraint('ck_bidnet_contract_status', 'bidnet_contracts', type_='check')
    op.create_check_constraint('ck_bidnet_contract_status', 'bidnet_contracts', "status IN ('draft','pending_approval','changes_requested','rejected','approved','sent','accepted','declined')")
    op.drop_column('bidnet_settings', 'contract')
