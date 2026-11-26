"""Source-authorized external mail without internal task access."""
from alembic import op
import sqlalchemy as sa

revision='20261124_auction_notices'
down_revision='20261124_auction_foundation'
branch_labels=depends_on=None

def upgrade():
    op.add_column('work_notifications',sa.Column('external_recipient',sa.Boolean(),nullable=False,server_default=sa.false()))

def downgrade():
    op.drop_column('work_notifications','external_recipient')
