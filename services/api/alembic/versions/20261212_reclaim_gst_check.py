"""RECLAIM: automatic GSTIN check results, and approval when the check passes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261212_reclaim_gst_check'
down_revision='20261211_password_resets'
branch_labels=depends_on=None


def upgrade():
    op.add_column('reclaim_settings',sa.Column('auto_approve',sa.Boolean,nullable=False,server_default=sa.true()))
    op.add_column('reclaim_accounts',sa.Column('gst_outcome',sa.String(20),nullable=False,server_default=''))
    op.add_column('reclaim_accounts',sa.Column('gst_check',JSONB,nullable=False,server_default='{}'))


def downgrade():
    op.drop_column('reclaim_accounts','gst_check'); op.drop_column('reclaim_accounts','gst_outcome'); op.drop_column('reclaim_settings','auto_approve')
