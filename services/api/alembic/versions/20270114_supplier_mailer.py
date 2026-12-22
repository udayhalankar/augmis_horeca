"""Supplier mailer: one follow-up per invitation and registrations traced back to the invitation.

Revision ID: 20270114_supplier_mailer
Revises: 20270113_bidnet_rules
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = '20270114_supplier_mailer'
down_revision = '20270113_bidnet_rules'
branch_labels = None
depends_on = None

OLD = "status IN ('new','approved','invited','rejected','duplicate','opted_out')"
NEW = "status IN ('new','approved','invited','registered','rejected','duplicate','opted_out')"


def upgrade():
    op.add_column('supplier_leads', sa.Column('followed_up_at', sa.DateTime(timezone=True)))
    op.add_column('supplier_leads', sa.Column('registered_at', sa.DateTime(timezone=True)))
    op.add_column('supplier_leads', sa.Column('application_id', UUID(as_uuid=True), sa.ForeignKey('supplier_applications.id')))
    op.drop_constraint('ck_supplier_lead_status', 'supplier_leads', type_='check')
    op.create_check_constraint('ck_supplier_lead_status', 'supplier_leads', NEW)


def downgrade():
    op.execute("UPDATE supplier_leads SET status = 'invited' WHERE status = 'registered'")
    op.drop_constraint('ck_supplier_lead_status', 'supplier_leads', type_='check')
    op.create_check_constraint('ck_supplier_lead_status', 'supplier_leads', OLD)
    op.drop_column('supplier_leads', 'application_id')
    op.drop_column('supplier_leads', 'registered_at')
    op.drop_column('supplier_leads', 'followed_up_at')
