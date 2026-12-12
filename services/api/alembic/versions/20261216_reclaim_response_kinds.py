"""RECLAIM responses: accept a request as posted, or offer different terms (price, date, what is included) with an optional
short note that may not carry contact details."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261216_reclaim_response_kinds'
down_revision='20261215_reclaim_worldwide'
branch_labels=depends_on=None


def upgrade():
    op.add_column('reclaim_responses',sa.Column('kind',sa.String(10),nullable=False,server_default='counter'))
    op.add_column('reclaim_responses',sa.Column('included',JSONB,nullable=False,server_default='[]'))
    op.alter_column('reclaim_responses','message',server_default='')
    op.create_check_constraint('ck_reclaim_response_kind','reclaim_responses',"kind IN ('accept','counter')")


def downgrade():
    op.drop_constraint('ck_reclaim_response_kind','reclaim_responses',type_='check')
    op.drop_column('reclaim_responses','included'); op.drop_column('reclaim_responses','kind')
