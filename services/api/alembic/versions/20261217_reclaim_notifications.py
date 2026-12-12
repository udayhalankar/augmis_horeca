"""RECLAIM notifications: an outbox of emails and WhatsApp messages, and each account's choices."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision='20261217_reclaim_notifications'
down_revision='20261216_reclaim_response_kinds'
branch_labels=depends_on=None


def upgrade():
    op.add_column('reclaim_accounts',sa.Column('notify_email',sa.Boolean,nullable=False,server_default=sa.true()))
    op.add_column('reclaim_accounts',sa.Column('notify_whatsapp',sa.Boolean,nullable=False,server_default=sa.false()))   # WhatsApp needs the person's opt-in
    op.create_table('reclaim_notifications',sa.Column('id',UUID(as_uuid=True),primary_key=True),
        sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False,index=True),
        sa.Column('case_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cases.id'),nullable=True,index=True),
        sa.Column('event',sa.String(30),nullable=False),sa.Column('channel',sa.String(10),nullable=False),sa.Column('recipient',sa.String(254),nullable=False),
        sa.Column('subject',sa.String(200),nullable=False),sa.Column('body',sa.Text,nullable=False),sa.Column('params',sa.JSON,nullable=False),
        sa.Column('status',sa.String(10),nullable=False,index=True),sa.Column('attempts',sa.Integer,nullable=False),sa.Column('last_error',sa.String(300),nullable=False),
        sa.Column('sent_at',sa.DateTime(timezone=True),nullable=True),
        sa.CheckConstraint("channel IN ('email','whatsapp')",name='ck_reclaim_notification_channel'),
        sa.CheckConstraint("status IN ('pending','sent','failed','skipped')",name='ck_reclaim_notification_status'))


def downgrade():
    op.drop_table('reclaim_notifications'); op.drop_column('reclaim_accounts','notify_whatsapp'); op.drop_column('reclaim_accounts','notify_email')
