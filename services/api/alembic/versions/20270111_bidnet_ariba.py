"""BIDNET, second step (after comparing with the original screen designs):

- bidnet_settings: the company's supplier compliance policy (which checks are required, penalty or exclusion).
- bidnet_scorecards.compliance: the compliance checklist frozen when the award is sent for approval.
- bidnet_contract_steps: a step can name a specific person, be mandatory, and a stage can need all or at least N approvals.
- bidnet_cases: a tag, escalation and priority.
- bidnet_sign_codes: one-time codes for supplier e-signature. Like reclaim_phone_codes it is kept out of the change
  history: its code_hash protects a 6-digit code, and copying it into audit_events would widen who can try to guess it.

Revision ID: 20270111_bidnet_ariba
Revises: 20270110_bidnet
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = '20270111_bidnet_ariba'
down_revision = '20270110_bidnet'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('bidnet_settings',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('compliance', JSONB, nullable=False),
        sa.Column('updated_by', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('version', sa.Integer, nullable=False))
    op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON bidnet_settings FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON bidnet_settings FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')

    op.add_column('bidnet_scorecards', sa.Column('compliance', JSONB, nullable=False, server_default='{}'))

    op.add_column('bidnet_contract_steps', sa.Column('assignee_id', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True))
    op.add_column('bidnet_contract_steps', sa.Column('mandatory', sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column('bidnet_contract_steps', sa.Column('rule', sa.String(10), nullable=False, server_default='all'))
    op.add_column('bidnet_contract_steps', sa.Column('min_approvals', sa.Integer, nullable=False, server_default='0'))
    op.create_check_constraint('ck_bidnet_step_rule', 'bidnet_contract_steps', "rule IN ('all','min')")

    op.add_column('bidnet_cases', sa.Column('tag', sa.String(30), nullable=False, server_default=''))
    op.add_column('bidnet_cases', sa.Column('priority', sa.String(10), nullable=False, server_default='normal'))
    op.add_column('bidnet_cases', sa.Column('escalated_to', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True))
    op.add_column('bidnet_cases', sa.Column('escalated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_bidnet_case_priority', 'bidnet_cases', "priority IN ('normal','high')")

    op.create_table('bidnet_sign_codes',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('company_id', UUID(as_uuid=True), sa.ForeignKey('companies.id'), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('contract_id', UUID(as_uuid=True), sa.ForeignKey('bidnet_contracts.id'), nullable=False, index=True),
        sa.Column('user_id', UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('code_hash', sa.String(64), nullable=False),
        sa.Column('attempts', sa.Integer, nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_table('bidnet_sign_codes')
    op.drop_constraint('ck_bidnet_case_priority', 'bidnet_cases')
    for col in ('escalated_at', 'escalated_to', 'priority', 'tag'): op.drop_column('bidnet_cases', col)
    op.drop_constraint('ck_bidnet_step_rule', 'bidnet_contract_steps')
    for col in ('min_approvals', 'rule', 'mandatory', 'assignee_id'): op.drop_column('bidnet_contract_steps', col)
    op.drop_column('bidnet_scorecards', 'compliance')
    op.drop_table('bidnet_settings')
