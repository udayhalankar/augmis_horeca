"""RECLAIM: approved providers change what they offer; services in a new group wait for a staff check."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261214_reclaim_service_changes'
down_revision='20261213_reclaim_marketplace'
branch_labels=depends_on=None


def upgrade():
    op.add_column('reclaim_accounts',sa.Column('requested_service_ids',JSONB,nullable=False,server_default='[]'))


def downgrade():
    op.drop_column('reclaim_accounts','requested_service_ids')
