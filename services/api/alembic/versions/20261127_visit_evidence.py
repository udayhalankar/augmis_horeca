"""Separate per-visit planning pins and explicit manual evidence."""
from alembic import op
import sqlalchemy as sa
revision='20261127_visit_evidence'
down_revision='20261127_operations_maps'
branch_labels=depends_on=None

def upgrade():
    op.add_column('crm_visits',sa.Column('planned_location_id',sa.UUID(),sa.ForeignKey('location_selections.id')))
    op.add_column('crm_visits',sa.Column('verification_status',sa.String(30),nullable=False,server_default='gps_verified'))
    for column in ['reference_latitude','reference_longitude','distance_metres']:
        op.alter_column('crm_visits',column,existing_type=sa.Float(),nullable=True)

def downgrade():
    raise RuntimeError('Location evidence is retained; restore the verified backup.')
