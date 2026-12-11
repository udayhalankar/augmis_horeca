"""RECLAIM marketplace: people and businesses, one account to ask for and offer services, provider applications with
encrypted documents, service categories and pricing models, provider subscriptions, cases and responses."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261213_reclaim_marketplace'
down_revision='20261212_reclaim_gst_check'
branch_labels=depends_on=None


def base():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.add_column('reclaim_settings',sa.Column('subscription_fee',sa.Numeric(10,2),nullable=False,server_default='499'))
    op.add_column('reclaim_services',sa.Column('category',sa.String(20),nullable=False,server_default='business'))
    op.add_column('reclaim_services',sa.Column('model',sa.String(20),nullable=False,server_default='commission'))
    for name, column in (('holder',sa.Column('holder',sa.String(10),nullable=False,server_default='business')),
                         ('provider_status',sa.Column('provider_status',sa.String(20),nullable=False,server_default='none')),
                         ('pan_encrypted',sa.Column('pan_encrypted',sa.LargeBinary,nullable=True)),
                         ('pan_last4',sa.Column('pan_last4',sa.String(4),nullable=False,server_default='')),
                         ('qualification',sa.Column('qualification',sa.Text,nullable=False,server_default=''))):
        op.add_column('reclaim_accounts',column)
    op.alter_column('reclaim_accounts','gstin',server_default='')
    op.drop_constraint('ck_reclaim_account_kind','reclaim_accounts',type_='check')
    op.drop_constraint('ck_reclaim_account_status','reclaim_accounts',type_='check')
    # Asking for services needs no approval any more; a provider's old status becomes its application status.
    op.execute("UPDATE reclaim_accounts SET provider_status = CASE WHEN kind = 'provider' THEN (CASE WHEN status = 'suspended' THEN 'approved' ELSE status END) ELSE 'none' END")
    op.execute("UPDATE reclaim_accounts SET status = CASE WHEN status = 'suspended' THEN 'suspended' ELSE 'active' END")
    op.drop_column('reclaim_accounts','kind')
    op.alter_column('reclaim_accounts','status',server_default='active')
    op.create_check_constraint('ck_reclaim_account_holder','reclaim_accounts',"holder IN ('individual','business')")
    op.create_check_constraint('ck_reclaim_account_status','reclaim_accounts',"status IN ('active','suspended')")
    op.create_check_constraint('ck_reclaim_provider_status','reclaim_accounts',"provider_status IN ('none','pending','returned','approved','rejected')")
    op.create_index('ix_reclaim_accounts_provider_status','reclaim_accounts',['provider_status'])
    account=lambda: sa.Column('account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False,index=True)
    user=lambda name, null=False: sa.Column(name,UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=null)
    op.create_table('reclaim_documents',*base(),account(),sa.Column('kind',sa.String(20),nullable=False),sa.Column('filename',sa.String(200),nullable=False),
        sa.Column('content_type',sa.String(60),nullable=False),sa.Column('size',sa.Integer,nullable=False),sa.Column('encrypted',sa.LargeBinary,nullable=False),user('uploaded_by'),
        sa.CheckConstraint("kind IN ('pan','id_proof','qualification','other')",name='ck_reclaim_document_kind'))
    op.create_table('reclaim_subscriptions',*base(),account(),sa.Column('starts_on',sa.Date,nullable=False),sa.Column('ends_on',sa.Date,nullable=False),
        sa.Column('amount',sa.Numeric(10,2),nullable=False),sa.Column('reference',sa.String(120),nullable=False),user('recorded_by'),sa.Column('status',sa.String(10),nullable=False))
    op.create_table('reclaim_cases',*base(),sa.Column('code',sa.String(20),nullable=False),account(),user('created_by'),
        sa.Column('service_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_services.id'),nullable=False,index=True),
        sa.Column('city_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cities.id'),nullable=False,index=True),
        sa.Column('title',sa.String(120),nullable=False),sa.Column('details',sa.Text,nullable=False),sa.Column('locality',sa.String(120),nullable=False),
        sa.Column('address',sa.Text,nullable=False),sa.Column('contact_phone',sa.String(10),nullable=False),sa.Column('preferred_date',sa.Date,nullable=True),
        sa.Column('budget',sa.Numeric(12,2),nullable=True),sa.Column('status',sa.String(20),nullable=False,index=True),sa.Column('flags',JSONB,nullable=False),
        sa.Column('published_at',sa.DateTime(timezone=True),nullable=True),sa.Column('accepted_response_id',UUID(as_uuid=True),nullable=True),
        sa.Column('review_note',sa.Text,nullable=False),user('reviewed_by',True),sa.Column('closed_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('version',sa.Integer,nullable=False),sa.UniqueConstraint('company_id','code',name='uq_reclaim_case_code'),
        sa.CheckConstraint("status IN ('open','in_review','returned','rejected','accepted','closed','cancelled')",name='ck_reclaim_case_status'))
    op.create_table('reclaim_responses',*base(),sa.Column('case_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cases.id'),nullable=False,index=True),account(),
        user('user_id'),sa.Column('price',sa.Numeric(12,2),nullable=False),sa.Column('message',sa.Text,nullable=False),sa.Column('available_on',sa.Date,nullable=True),
        sa.Column('status',sa.String(10),nullable=False),sa.Column('version',sa.Integer,nullable=False),
        sa.CheckConstraint("status IN ('sent','withdrawn','accepted','declined')",name='ck_reclaim_response_status'))
    op.create_index('uq_reclaim_response_live','reclaim_responses',['case_id','account_id'],unique=True,postgresql_where=sa.text("status IN ('sent','accepted')"))


def downgrade():
    raise NotImplementedError('RECLAIM marketplace changes are not reversible: restore from backup.')
