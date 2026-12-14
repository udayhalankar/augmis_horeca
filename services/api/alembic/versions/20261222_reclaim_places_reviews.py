"""RECLAIM: places down to areas and temples, provider suggestions for services and places, provider profiles, and reviews."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261222_reclaim_places_reviews'
down_revision='20261221_reclaim_deposit_opened'
branch_labels=depends_on=None


def suggestion_columns(table):
    op.add_column(table,sa.Column('proposed_by',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=True))
    op.add_column(table,sa.Column('proposal',sa.String(10),nullable=False,server_default=''))
    op.add_column(table,sa.Column('proposal_note',sa.Text,nullable=False,server_default=''))


def upgrade():
    suggestion_columns('reclaim_services'); suggestion_columns('reclaim_cities')
    op.add_column('reclaim_cities',sa.Column('district',sa.String(80),nullable=False,server_default=''))
    op.add_column('reclaim_cities',sa.Column('kind',sa.String(10),nullable=False,server_default='city'))
    op.add_column('reclaim_cities',sa.Column('parent_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cities.id'),nullable=True))
    op.create_check_constraint('ck_reclaim_place_kind','reclaim_cities',"kind IN ('city','town','area')")
    op.drop_index('uq_reclaim_city_name',table_name='reclaim_cities')
    op.create_index('uq_reclaim_place_name','reclaim_cities',['company_id',sa.text('lower(name)'),sa.text('lower(district)'),sa.text('lower(state)')],unique=True)
    op.add_column('reclaim_accounts',sa.Column('qualification_checked_at',sa.DateTime(timezone=True),nullable=True))
    op.add_column('reclaim_accounts',sa.Column('about',sa.Text,nullable=False,server_default=''))
    op.add_column('reclaim_accounts',sa.Column('languages',JSONB,nullable=False,server_default='[]'))
    # providers approved before profiles existed: their qualification was checked when they were approved
    op.execute("UPDATE reclaim_accounts SET qualification_checked_at = reviewed_at WHERE provider_status = 'approved'")
    op.create_table('reclaim_reviews',sa.Column('id',UUID(as_uuid=True),primary_key=True),
                    sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
                    sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
                    sa.Column('case_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_cases.id'),nullable=False),
                    sa.Column('provider_account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False,index=True),
                    sa.Column('requester_account_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_accounts.id'),nullable=False),
                    sa.Column('written_by',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False),
                    sa.Column('stars',sa.Integer,nullable=False),sa.Column('comment',sa.Text,nullable=False,server_default=''),
                    sa.Column('reply',sa.Text,nullable=False,server_default=''),sa.Column('replied_at',sa.DateTime(timezone=True)),
                    sa.Column('hidden',sa.Boolean,nullable=False,server_default=sa.false()),sa.Column('hidden_note',sa.Text,nullable=False,server_default=''),
                    sa.UniqueConstraint('case_id',name='uq_reclaim_review_case'),sa.CheckConstraint('stars BETWEEN 1 AND 5',name='ck_reclaim_review_stars'))


def downgrade():
    op.drop_table('reclaim_reviews')
    for col in ('languages','about','qualification_checked_at'): op.drop_column('reclaim_accounts',col)
    op.drop_index('uq_reclaim_place_name',table_name='reclaim_cities')
    op.create_index('uq_reclaim_city_name','reclaim_cities',['company_id',sa.text('lower(name)'),sa.text('lower(state)')],unique=True)
    op.drop_constraint('ck_reclaim_place_kind','reclaim_cities')
    for col in ('parent_id','kind','district'): op.drop_column('reclaim_cities',col)
    for t in ('reclaim_cities','reclaim_services'):
        for col in ('proposal_note','proposal','proposed_by'): op.drop_column(t,col)
