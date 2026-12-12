"""RECLAIM: sign-in by mobile number, locations (registration, posting, during the service), web meetings, and each request's history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261220_reclaim_phone_history'
down_revision='20261219_reclaim_updates_seen'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.add_column('reclaim_accounts',sa.Column('registered_at_place',JSONB,nullable=False,server_default='{}'))
    op.add_column('reclaim_members',sa.Column('phone',sa.String(16),nullable=True))
    op.create_index('uq_reclaim_member_phone','reclaim_members',['phone'],unique=True,postgresql_where=sa.text("status = 'active' AND phone IS NOT NULL"))
    for name,col in (('completion_seen_at',sa.DateTime(timezone=True)),('meeting_at',sa.DateTime(timezone=True)),('service_started_at',sa.DateTime(timezone=True))):
        op.add_column('reclaim_cases',sa.Column(name,col,nullable=True))
    op.add_column('reclaim_cases',sa.Column('submitted_at_place',JSONB,nullable=False,server_default='{}'))
    op.add_column('reclaim_cases',sa.Column('meeting_kind',sa.String(10),nullable=False,server_default=''))
    op.add_column('reclaim_cases',sa.Column('meeting_url',sa.String(500),nullable=False,server_default=''))
    # finished requests from before this change count as seen, so Home does not suddenly show them again
    op.execute("UPDATE reclaim_cases SET completion_seen_at = closed_at WHERE status = 'closed'")
    op.create_table('reclaim_phone_codes',sa.Column('id',UUID(as_uuid=True),primary_key=True),
                    sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
                    sa.Column('phone',sa.String(16),nullable=False,index=True),sa.Column('code_hash',sa.String(64),nullable=False),
                    sa.Column('attempts',sa.Integer,nullable=False,server_default='0'),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),
                    sa.Column('verified_at',sa.DateTime(timezone=True)),sa.Column('token_hash',sa.String(64),unique=True),
                    sa.Column('used_at',sa.DateTime(timezone=True)),sa.Column('ip',sa.String(64),nullable=False,server_default=''),
                    sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('reclaim_case_locations',*owned(),sa.Column('case_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cases.id'),nullable=False,index=True),
                    sa.Column('account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False),
                    sa.Column('user_id',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False),
                    sa.Column('lat',sa.Numeric(9,6),nullable=False),sa.Column('lng',sa.Numeric(9,6),nullable=False),sa.Column('accuracy',sa.Integer,nullable=False,server_default='0'))
    op.create_table('reclaim_case_events',*owned(),sa.Column('case_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cases.id'),nullable=False,index=True),
                    sa.Column('actor_id',UUID(as_uuid=True),sa.ForeignKey('users.id')),sa.Column('actor',sa.String(12),nullable=False),
                    sa.Column('kind',sa.String(40),nullable=False),sa.Column('text',sa.Text,nullable=False),sa.Column('seen_by',JSONB,nullable=False,server_default='[]'),
                    sa.Column('provider_account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id')))


def downgrade():
    op.drop_table('reclaim_case_events'); op.drop_table('reclaim_case_locations'); op.drop_table('reclaim_phone_codes')
    for name in ('completion_seen_at','meeting_at','service_started_at','submitted_at_place','meeting_kind','meeting_url'): op.drop_column('reclaim_cases',name)
    op.drop_index('uq_reclaim_member_phone','reclaim_members'); op.drop_column('reclaim_members','phone')
    op.drop_column('reclaim_accounts','registered_at_place')
