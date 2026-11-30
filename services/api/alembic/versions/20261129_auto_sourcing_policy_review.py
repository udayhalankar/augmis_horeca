"""Auto-sourcing policies are submitted to, and decided in, the central approval inbox."""
from alembic import op
revision='20261129_auto_sourcing_review'
down_revision='20261128_auto_sourcing'
branch_labels=depends_on=None


def upgrade():
    op.drop_constraint('ck_auto_sourcing_policy_status','auto_sourcing_policies',type_='check')
    op.create_check_constraint('ck_auto_sourcing_policy_status','auto_sourcing_policies',"status IN ('draft','pending_approval','approved','rejected','suspended')")


def downgrade():
    raise RuntimeError('Business evidence is retained. Restore a verified project backup.')
