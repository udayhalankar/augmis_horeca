"""Competitor watch: count of AI product pictures created per run."""
from alembic import op
import sqlalchemy as sa
revision='20261205_competitor_pictures'
down_revision='20261204_competitor_watch'
branch_labels=depends_on=None


def upgrade():
    op.add_column('competitor_runs',sa.Column('pictures',sa.Integer,nullable=False,server_default='0'))


def downgrade():
    op.drop_column('competitor_runs','pictures')
