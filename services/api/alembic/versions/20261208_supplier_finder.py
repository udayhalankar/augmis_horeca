"""Supplier finder agent: searches, supplier leads with sourced evidence, and invitation opt-outs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261208_supplier_finder'
down_revision='20261207_competitor_modes'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    J = lambda name, default='[]': sa.Column(name,JSONB,nullable=False,server_default=default)  # noqa: E731
    I = lambda name: sa.Column(name,sa.Integer,nullable=False,server_default='0')  # noqa: E731
    S = lambda name, n: sa.Column(name,sa.String(n),nullable=False,server_default='')  # noqa: E731
    op.create_table('supplier_finder_searches',*owned(),
        sa.Column('created_by',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False),J('categories'),sa.Column('area',sa.String(160),nullable=False),
        S('state_code',2),S('keywords',300),sa.Column('max_leads',sa.Integer,nullable=False,server_default='15'),sa.Column('status',sa.String(12),nullable=False,server_default='queued'),
        sa.Column('stop_requested',sa.Boolean,nullable=False,server_default=sa.false()),sa.Column('started_at',sa.DateTime(timezone=True)),sa.Column('finished_at',sa.DateTime(timezone=True)),
        I('candidates'),I('leads_created'),I('duplicates'),I('sites_checked'),I('web_searches'),I('ai_input_tokens'),I('ai_output_tokens'),J('log'),S('message',500),
        sa.CheckConstraint("status IN ('queued','running','completed','failed','cancelled')",name='ck_supplier_search_status'),
        sa.CheckConstraint('max_leads BETWEEN 1 AND 50',name='ck_supplier_search_size'))
    op.create_table('supplier_leads',*owned(),
        sa.Column('search_id',UUID(as_uuid=True),sa.ForeignKey('supplier_finder_searches.id'),index=True),sa.Column('company_name',sa.String(200),nullable=False),
        S('website',300),S('domain',200),S('city',120),S('state',80),sa.Column('summary',sa.Text,nullable=False,server_default=''),J('supplies'),S('business_type',40),
        I('fit'),I('score'),J('reasons'),J('gstins'),J('fssai'),J('certifications'),J('emails'),J('phones'),J('sources'),J('pages_checked'),
        sa.Column('status',sa.String(12),nullable=False,server_default='new'),sa.Column('duplicate_supplier_id',UUID(as_uuid=True),sa.ForeignKey('suppliers.id')),
        S('invite_email',254),S('invite_token',64),S('invite_channel',10),sa.Column('invited_at',sa.DateTime(timezone=True)),
        sa.Column('reviewed_by',UUID(as_uuid=True),sa.ForeignKey('users.id')),sa.Column('reviewed_at',sa.DateTime(timezone=True)),S('note',500),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint("status IN ('new','approved','invited','rejected','duplicate','opted_out')",name='ck_supplier_lead_status'))
    op.create_index('uq_supplier_lead_domain','supplier_leads',['company_id','domain'],unique=True,postgresql_where=sa.text("domain <> ''"))
    op.create_index('uq_supplier_lead_invite_token','supplier_leads',['invite_token'],unique=True,postgresql_where=sa.text("invite_token <> ''"))
    op.create_table('supplier_finder_optouts',*owned(),S('email',254),S('domain',200),S('reason',300),sa.Column('source',sa.String(10),nullable=False,server_default='link'),
        sa.UniqueConstraint('company_id','email','domain',name='uq_supplier_optout'))


def downgrade():
    op.drop_table('supplier_finder_optouts')
    op.drop_index('uq_supplier_lead_invite_token','supplier_leads'); op.drop_index('uq_supplier_lead_domain','supplier_leads')
    op.drop_table('supplier_leads'); op.drop_table('supplier_finder_searches')
