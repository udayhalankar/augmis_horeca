"""BIDNET, fourth step: sourcing rules at company / buyer / auction level, supplier deviations, bid deposits,
"not accepted" and "cancelled" contracts, and withdrawn auction awards (when a winner does not sign).

Revision ID: 20270113_bidnet_rules
Revises: 20270112_bidnet_contract_rules
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = '20270113_bidnet_rules'
down_revision = '20270112_bidnet_contract_rules'
branch_labels = None
depends_on = None

CONTRACT_OLD = "('draft','extras_quote','extras_quoted','pending_approval','changes_requested','rejected','approved','sent','accepted','declined')"
CONTRACT_NEW = "('draft','extras_quote','extras_quoted','pending_approval','changes_requested','rejected','approved','sent','accepted','declined','not_accepted','cancelled')"


def base(*cols):
    return [sa.Column('id', UUID(as_uuid=True), primary_key=True),
            sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), *cols,
            sa.Column('version', sa.Integer, nullable=False)]


def audited(table):
    op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')


def upgrade():
    op.add_column('bidnet_settings', sa.Column('rules', JSONB, nullable=False, server_default='{}'))
    op.create_table('bidnet_buyer_rules', *base(
        sa.Column('buyer_id', UUID(as_uuid=True), nullable=False, index=True),
        sa.Column('values', JSONB, nullable=False, server_default='{}'),
        sa.Column('updated_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False)),
        sa.UniqueConstraint('company_id', 'buyer_id'))
    audited('bidnet_buyer_rules')
    op.create_table('bidnet_deviations', *base(
        sa.Column('supplier_id', UUID(as_uuid=True), sa.ForeignKey('suppliers.id'), nullable=False, index=True),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('auction_id', UUID(as_uuid=True), sa.ForeignKey('sourcing_auctions.id'), nullable=True),
        sa.Column('contract_id', UUID(as_uuid=True), sa.ForeignKey('bidnet_contracts.id'), nullable=True),
        sa.Column('note', sa.Text, nullable=False, server_default=''),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('recorded_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='active'),
        sa.Column('withdrawn_reason', sa.Text, nullable=False, server_default='')),
        sa.CheckConstraint("kind IN ('non_acceptance','missed_deadline','withdrawn_after_award','other')", name='ck_bidnet_deviation_kind'),
        sa.CheckConstraint("status IN ('active','withdrawn')", name='ck_bidnet_deviation_status'))
    audited('bidnet_deviations')
    op.create_table('bidnet_deposits', *base(
        sa.Column('auction_id', UUID(as_uuid=True), sa.ForeignKey('sourcing_auctions.id'), nullable=False, index=True),
        sa.Column('revision', sa.Integer, nullable=False),
        sa.Column('supplier_id', UUID(as_uuid=True), sa.ForeignKey('suppliers.id'), nullable=False, index=True),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('reference', sa.String(200), nullable=False),
        sa.Column('received_on', sa.Date, nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='received'),
        sa.Column('note', sa.Text, nullable=False, server_default=''),
        sa.Column('recorded_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False)),
        sa.UniqueConstraint('auction_id', 'revision', 'supplier_id'),
        sa.CheckConstraint("status IN ('received','refunded','forfeit_recorded')", name='ck_bidnet_deposit_status'))
    audited('bidnet_deposits')
    op.drop_constraint('ck_bidnet_contract_status', 'bidnet_contracts', type_='check')
    op.create_check_constraint('ck_bidnet_contract_status', 'bidnet_contracts', f"status IN {CONTRACT_NEW}")
    op.drop_constraint('ck_auction_award_status', 'sourcing_auction_awards', type_='check')
    op.create_check_constraint('ck_auction_award_status', 'sourcing_auction_awards', "status IN ('pending_approval','approved','rejected','withdrawn')")
    # A withdrawn award no longer holds the revision, so the next bidder can be awarded.
    op.drop_index('uq_auction_active_award', table_name='sourcing_auction_awards')
    op.create_index('uq_auction_active_award', 'sourcing_auction_awards', ['auction_id', 'revision'], unique=True,
                    postgresql_where=sa.text("status NOT IN ('rejected','withdrawn')"))


def downgrade():
    op.drop_constraint('ck_auction_award_status', 'sourcing_auction_awards', type_='check')
    op.drop_index('uq_auction_active_award', table_name='sourcing_auction_awards')
    op.create_index('uq_auction_active_award', 'sourcing_auction_awards', ['auction_id', 'revision'], unique=True, postgresql_where=sa.text("status <> 'rejected'"))
    op.create_check_constraint('ck_auction_award_status', 'sourcing_auction_awards', "status IN ('pending_approval','approved','rejected')")
    op.drop_constraint('ck_bidnet_contract_status', 'bidnet_contracts', type_='check')
    op.create_check_constraint('ck_bidnet_contract_status', 'bidnet_contracts', f"status IN {CONTRACT_OLD}")
    op.drop_table('bidnet_deposits')
    op.drop_table('bidnet_deviations')
    op.drop_table('bidnet_buyer_rules')
    op.drop_column('bidnet_settings', 'rules')
