"""RECLAIM completion: payment held by RECLAIM, proof of completion, disputes decided by arbitrators."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261218_reclaim_completion'
down_revision='20261217_reclaim_notifications'
branch_labels=depends_on=None


def owned(name, *columns, **kw):
    op.create_table(name, sa.Column('id',UUID(as_uuid=True),primary_key=True),
                    sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
                    sa.Column('created_at',sa.DateTime(timezone=True),nullable=False), *columns, **kw)


def upgrade():
    op.drop_constraint('ck_reclaim_case_status','reclaim_cases',type_='check')
    op.create_check_constraint('ck_reclaim_case_status','reclaim_cases',"status IN ('open','in_review','returned','rejected','accepted','delivered','disputed','closed','cancelled')")
    op.add_column('reclaim_cases',sa.Column('delivered_at',sa.DateTime(timezone=True),nullable=True))
    op.add_column('reclaim_cases',sa.Column('review_until',sa.DateTime(timezone=True),nullable=True))
    op.add_column('reclaim_cases',sa.Column('reminded',JSONB,nullable=False,server_default='[]'))
    op.add_column('reclaim_cases',sa.Column('completed_how',sa.String(20),nullable=False,server_default=''))
    op.alter_column('reclaim_notifications','account_id',nullable=True)
    uid=lambda name, target, null=False, **kw: sa.Column(name,UUID(as_uuid=True),sa.ForeignKey(target),nullable=null,**kw)
    money=lambda name, null=True: sa.Column(name,sa.Numeric(12,2),nullable=null)
    owned('reclaim_payments',uid('case_id','reclaim_cases.id'),uid('response_id','reclaim_responses.id'),uid('payer_account_id','reclaim_accounts.id',index=True),
          uid('provider_account_id','reclaim_accounts.id',index=True),money('amount',False),sa.Column('commission_percent',sa.Numeric(5,2),nullable=False),
          money('provider_amount'),money('commission'),money('refund_amount'),sa.Column('status',sa.String(10),nullable=False,index=True),
          sa.Column('method',sa.String(20),nullable=False),sa.Column('reference',sa.String(120),nullable=False),uid('paid_by','users.id'),
          sa.Column('settled_at',sa.DateTime(timezone=True),nullable=True),sa.Column('settled_how',sa.String(20),nullable=False),
          sa.CheckConstraint("status IN ('held','released','refunded','split')",name='ck_reclaim_payment_status'),sa.UniqueConstraint('case_id',name='uq_reclaim_payment_case'))
    owned('reclaim_case_files',uid('case_id','reclaim_cases.id',index=True),uid('account_id','reclaim_accounts.id'),uid('uploaded_by','users.id'),
          sa.Column('kind',sa.String(10),nullable=False),sa.Column('filename',sa.String(200),nullable=False),sa.Column('content_type',sa.String(60),nullable=False),
          sa.Column('size',sa.Integer,nullable=False),sa.Column('encrypted',sa.LargeBinary,nullable=True),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),
          sa.Column('downloaded_at',sa.DateTime(timezone=True),nullable=True),sa.Column('removed_at',sa.DateTime(timezone=True),nullable=True),
          sa.CheckConstraint("kind IN ('proof','evidence')",name='ck_reclaim_case_file_kind'))
    owned('reclaim_disputes',sa.Column('code',sa.String(20),nullable=False),uid('case_id','reclaim_cases.id',index=True),uid('raised_by','users.id'),
          sa.Column('side',sa.String(10),nullable=False),sa.Column('reason',sa.Text,nullable=False),sa.Column('reply',sa.Text,nullable=False),
          sa.Column('status',sa.String(10),nullable=False,index=True),uid('arbitrator_id','users.id',True,index=True),uid('assigned_by','users.id',True),
          sa.Column('assigned_at',sa.DateTime(timezone=True),nullable=True),money('provider_amount'),sa.Column('decision',sa.Text,nullable=False),
          sa.Column('decided_at',sa.DateTime(timezone=True),nullable=True),sa.Column('version',sa.Integer,nullable=False),
          sa.CheckConstraint("status IN ('waiting','assigned','decided')",name='ck_reclaim_dispute_status'),sa.CheckConstraint("side IN ('requester','provider')",name='ck_reclaim_dispute_side'))
    op.create_index('uq_reclaim_dispute_live','reclaim_disputes',['case_id'],unique=True,postgresql_where=sa.text("status <> 'decided'"))


def downgrade():
    op.drop_table('reclaim_disputes'); op.drop_table('reclaim_case_files'); op.drop_table('reclaim_payments')
    op.execute("DELETE FROM reclaim_notifications WHERE account_id IS NULL"); op.alter_column('reclaim_notifications','account_id',nullable=False)
    for col in ('completed_how','reminded','review_until','delivered_at'): op.drop_column('reclaim_cases',col)
    op.execute("UPDATE reclaim_cases SET status='accepted' WHERE status IN ('delivered','disputed')")
    op.drop_constraint('ck_reclaim_case_status','reclaim_cases',type_='check')
    op.create_check_constraint('ck_reclaim_case_status','reclaim_cases',"status IN ('open','in_review','returned','rejected','accepted','closed','cancelled')")
