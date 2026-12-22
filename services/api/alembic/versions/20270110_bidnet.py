"""BIDNET: supplier scorecards, contracts with versions and approval steps, clarifications and disputes,
approval chains and the buyer team.

Every table gets the change history trigger (nexa_changes) and cannot be deleted from (nexa_retain).

Revision ID: 20270110_bidnet
Revises: 20270109_audit_all_tables
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = '20270110_bidnet'
down_revision = '20270109_audit_all_tables'
branch_labels = None
depends_on = None

TABLES = ('bidnet_scorecards', 'bidnet_approval_chains', 'bidnet_contracts', 'bidnet_contract_versions', 'bidnet_contract_steps',
          'bidnet_cases', 'bidnet_case_messages', 'bidnet_team_members', 'bidnet_role_permissions')


def owned():
    return [sa.Column('id', UUID(as_uuid=True), primary_key=True),
            sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False)]


def fk(name, table, nullable=False, index=False):
    return sa.Column(name, UUID(as_uuid=True), sa.ForeignKey(f'{table}.id'), nullable=nullable, index=index)


def upgrade():
    op.create_table('bidnet_scorecards', *owned(),
        fk('auction_id', 'sourcing_auctions', index=True), sa.Column('revision', sa.Integer, nullable=False),
        sa.Column('weights', JSONB, nullable=False), sa.Column('scores', JSONB, nullable=False),
        fk('selected_bid_id', 'sourcing_auction_bids', True), sa.Column('comment', sa.Text, nullable=False),
        fk('award_id', 'sourcing_auction_awards', True), fk('updated_by', 'users'), sa.Column('version', sa.Integer, nullable=False),
        sa.UniqueConstraint('auction_id', 'revision'))
    op.create_table('bidnet_approval_chains', *owned(),
        sa.Column('name', sa.String(160), nullable=False), sa.Column('match', sa.String(10), nullable=False),
        sa.Column('steps', JSONB, nullable=False), sa.Column('conditions', JSONB, nullable=False),
        sa.Column('priority', sa.Integer, nullable=False), sa.Column('is_active', sa.Boolean, nullable=False),
        fk('updated_by', 'users'), sa.Column('version', sa.Integer, nullable=False),
        sa.CheckConstraint("match IN ('all','any')", name='ck_bidnet_chain_match'))
    op.create_table('bidnet_contracts', *owned(),
        sa.Column('code', sa.String(30), nullable=False), fk('auction_id', 'sourcing_auctions', index=True),
        fk('award_id', 'sourcing_auction_awards'), fk('supplier_id', 'suppliers', index=True),
        fk('purchase_order_id', 'procurement_documents', True), sa.Column('status', sa.String(30), nullable=False, index=True),
        sa.Column('current', sa.Integer, nullable=False), fk('chain_id', 'bidnet_approval_chains', True),
        sa.Column('chain_name', sa.String(160), nullable=False), sa.Column('respond_by', sa.DateTime(timezone=True)),
        sa.Column('response', JSONB, nullable=False), fk('created_by', 'users'), sa.Column('version', sa.Integer, nullable=False),
        sa.UniqueConstraint('company_id', 'code'), sa.UniqueConstraint('award_id'),
        sa.CheckConstraint("status IN ('draft','pending_approval','changes_requested','rejected','approved','sent','accepted','declined')",
                           name='ck_bidnet_contract_status'))
    op.create_table('bidnet_contract_versions', *owned(),
        fk('contract_id', 'bidnet_contracts', index=True), sa.Column('number', sa.Integer, nullable=False),
        sa.Column('label', sa.String(200), nullable=False), sa.Column('terms', JSONB, nullable=False),
        sa.Column('lines', JSONB, nullable=False), sa.Column('documents', JSONB, nullable=False),
        sa.Column('subtotal', sa.Numeric(30, 2), nullable=False), sa.Column('tax', sa.Numeric(30, 2), nullable=False),
        sa.Column('total', sa.Numeric(30, 2), nullable=False), sa.Column('change_reason', sa.Text, nullable=False),
        fk('created_by', 'users'), sa.UniqueConstraint('contract_id', 'number'))
    op.create_table('bidnet_contract_steps', *owned(),
        fk('contract_id', 'bidnet_contracts', index=True), sa.Column('number', sa.Integer, nullable=False),
        sa.Column('position', sa.Integer, nullable=False), sa.Column('stage', sa.Integer, nullable=False),
        sa.Column('name', sa.String(120), nullable=False), sa.Column('lane', sa.String(40), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False), sa.Column('state', sa.String(20), nullable=False),
        fk('decided_by', 'users', True), sa.Column('decided_at', sa.DateTime(timezone=True)), sa.Column('comment', sa.Text, nullable=False),
        sa.UniqueConstraint('contract_id', 'number', 'position'),
        sa.CheckConstraint("state IN ('waiting','current','approved','rejected','changes_requested','skipped')", name='ck_bidnet_step_state'),
        sa.CheckConstraint("kind IN ('review','approval')", name='ck_bidnet_step_kind'))
    op.create_table('bidnet_cases', *owned(),
        sa.Column('code', sa.String(30), nullable=False), sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('subject', sa.String(300), nullable=False), fk('auction_id', 'sourcing_auctions', True, True),
        fk('contract_id', 'bidnet_contracts', True, True), fk('supplier_id', 'suppliers', index=True),
        sa.Column('status', sa.String(20), nullable=False, index=True), sa.Column('waiting_on', sa.String(20), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True)), sa.Column('converted_to', sa.Integer),
        fk('created_by', 'users'), sa.Column('version', sa.Integer, nullable=False),
        sa.UniqueConstraint('company_id', 'code'),
        sa.CheckConstraint("kind IN ('clarification','technical','dispute')", name='ck_bidnet_case_kind'),
        sa.CheckConstraint("status IN ('open','closed','converted')", name='ck_bidnet_case_status'),
        sa.CheckConstraint("waiting_on IN ('buyer','supplier','nobody')", name='ck_bidnet_case_waiting'))
    op.create_table('bidnet_case_messages', *owned(),
        fk('case_id', 'bidnet_cases', index=True), sa.Column('side', sa.String(20), nullable=False),
        fk('author_id', 'users'), sa.Column('body', sa.Text, nullable=False), sa.Column('attachments', JSONB, nullable=False),
        sa.CheckConstraint("side IN ('buyer','supplier','internal')", name='ck_bidnet_message_side'))
    op.create_table('bidnet_team_members', *owned(),
        fk('user_id', 'users'), sa.Column('role', sa.String(60), nullable=False), sa.Column('lane', sa.String(40), nullable=False),
        sa.Column('duty', sa.String(120), nullable=False), sa.Column('approval_limit', sa.Numeric(30, 2), nullable=False),
        sa.Column('is_active', sa.Boolean, nullable=False), sa.Column('version', sa.Integer, nullable=False),
        sa.UniqueConstraint('company_id', 'user_id'))
    op.create_table('bidnet_role_permissions', *owned(),
        sa.Column('role', sa.String(60), nullable=False), sa.Column('permissions', JSONB, nullable=False),
        sa.Column('version', sa.Integer, nullable=False), sa.UniqueConstraint('company_id', 'role'))
    for table in TABLES:
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table)
