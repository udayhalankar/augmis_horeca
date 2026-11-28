"""Retain provider address parts with explicit immutable location confirmation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261127_location_address'
down_revision='20261127_visit_evidence'
branch_labels=depends_on=None

def upgrade():
    op.add_column('location_selections',sa.Column('address_parts',JSONB(),nullable=False,server_default='{}'))

def downgrade():
    raise RuntimeError('Confirmed evidence is retained; restore a verified backup.')
