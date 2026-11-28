"""Explicit replenishing sites; existing sites never opt in implicitly."""
from alembic import op
import sqlalchemy as sa
revision='20261127_repl_sites'
down_revision='20261127_es01_05'
branch_labels=depends_on=None

def upgrade():
    op.add_column('warehouses',sa.Column('replenishment_enabled',sa.Boolean(),nullable=False,server_default='false'))

def downgrade():
    op.drop_column('warehouses','replenishment_enabled')
