"""Competitor watch: collection mode per site (html, browser, manual) and hand-entered prices without a run."""
from alembic import op
import sqlalchemy as sa
revision='20261207_competitor_modes'
down_revision='20261206_competitor_stop'
branch_labels=depends_on=None


def upgrade():
    op.add_column('competitor_sites',sa.Column('mode',sa.String(10),nullable=False,server_default='html'))
    op.create_check_constraint('ck_competitor_site_mode','competitor_sites',"mode IN ('html','browser','manual')")
    op.alter_column('competitor_observations','run_id',nullable=True)


def downgrade():
    op.execute('DELETE FROM competitor_observations WHERE run_id IS NULL')
    op.alter_column('competitor_observations','run_id',nullable=False)
    op.drop_constraint('ck_competitor_site_mode','competitor_sites',type_='check')
    op.drop_column('competitor_sites','mode')
