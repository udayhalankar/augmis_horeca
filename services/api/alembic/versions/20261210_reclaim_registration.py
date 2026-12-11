"""RECLAIM registration: requester and provider accounts, team members; RECLAIM opens for one company at a time."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261210_reclaim_registration'
down_revision='20261209_reclaim_foundation'
branch_labels=depends_on=None


def base():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    # The public sign-up pages serve the one company whose RECLAIM is open.
    op.create_index('uq_reclaim_one_open','reclaim_settings',[sa.text('(true)')],unique=True,postgresql_where=sa.text('is_open'))
    user=lambda name: sa.Column(name,UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=True)
    when=lambda name, null=True: sa.Column(name,sa.DateTime(timezone=True),nullable=null)
    op.create_table('reclaim_accounts',*base(),sa.Column('code',sa.String(20),nullable=False),sa.Column('kind',sa.String(20),nullable=False),
        sa.Column('status',sa.String(20),nullable=False,index=True),sa.Column('legal_name',sa.String(200),nullable=False),sa.Column('trade_name',sa.String(200),nullable=False),
        sa.Column('gstin',sa.String(15),nullable=False),sa.Column('contact_name',sa.String(150),nullable=False),sa.Column('phone',sa.String(10),nullable=False),
        sa.Column('email',sa.String(254),nullable=False),sa.Column('address',sa.Text,nullable=False),sa.Column('pincode',sa.String(6),nullable=False),
        sa.Column('city_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cities.id'),nullable=False),sa.Column('service_ids',JSONB,nullable=False),
        sa.Column('city_ids',JSONB,nullable=False),sa.Column('experience',sa.Text,nullable=False),sa.Column('terms_version',sa.String(40),nullable=False),
        when('terms_accepted_at',False),when('submitted_at',False),user('gst_confirmed_by'),when('gst_confirmed_at'),sa.Column('review_note',sa.Text,nullable=False),
        user('reviewed_by'),when('reviewed_at'),sa.Column('version',sa.Integer,nullable=False),
        sa.UniqueConstraint('company_id','code',name='uq_reclaim_account_code'),
        sa.CheckConstraint("kind IN ('requester','provider')",name='ck_reclaim_account_kind'),
        sa.CheckConstraint("status IN ('pending','returned','approved','rejected','suspended')",name='ck_reclaim_account_status'))
    op.create_table('reclaim_members',*base(),sa.Column('account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False,index=True),
        user('user_id'),sa.Column('email',sa.String(254),nullable=False),sa.Column('full_name',sa.String(150),nullable=False),sa.Column('role',sa.String(10),nullable=False),
        sa.Column('status',sa.String(10),nullable=False),sa.Column('invite_token_hash',sa.String(64),nullable=True),when('invite_expires_at'),user('invited_by'),
        when('joined_at'),when('ended_at'),
        sa.CheckConstraint("role IN ('owner','member')",name='ck_reclaim_member_role'),
        sa.CheckConstraint("status IN ('invited','active','removed','cancelled')",name='ck_reclaim_member_status'))
    op.create_index('uq_reclaim_member_user','reclaim_members',['user_id'],unique=True,postgresql_where=sa.text("status = 'active'"))
    op.create_index('uq_reclaim_member_invite','reclaim_members',['invite_token_hash'],unique=True,postgresql_where=sa.text('invite_token_hash IS NOT NULL'))


def downgrade():
    op.drop_table('reclaim_members'); op.drop_table('reclaim_accounts'); op.drop_index('uq_reclaim_one_open','reclaim_settings')
