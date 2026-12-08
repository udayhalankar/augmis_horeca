"""Competitor watch: stop a run (stop_requested flag and a 'cancelled' status)."""
from alembic import op
import sqlalchemy as sa
revision='20261206_competitor_stop'
down_revision='20261205_competitor_pictures'
branch_labels=depends_on=None


def upgrade():
    op.add_column('competitor_runs',sa.Column('stop_requested',sa.Boolean,nullable=False,server_default=sa.false()))
    op.drop_constraint('ck_competitor_run_status','competitor_runs',type_='check')
    op.create_check_constraint('ck_competitor_run_status','competitor_runs',"status IN ('queued','running','completed','blocked','failed','cancelled')")


def downgrade():
    op.execute("UPDATE competitor_runs SET status='failed' WHERE status='cancelled'")
    op.drop_constraint('ck_competitor_run_status','competitor_runs',type_='check')
    op.create_check_constraint('ck_competitor_run_status','competitor_runs',"status IN ('queued','running','completed','blocked','failed')")
    op.drop_column('competitor_runs','stop_requested')
