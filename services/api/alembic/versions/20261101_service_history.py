"""Preserve original complaint events and evidence."""
from alembic import op
revision='20261101_service_history'
down_revision='9d66eb8c7da8'
branch_labels=None
depends_on=None
def upgrade():
    for table in ('service_events','service_attachments'):
        op.execute(f'CREATE TRIGGER immutable_service_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION finance_immutable()')
def downgrade():
    for table in ('service_events','service_attachments'):
        op.execute(f'DROP TRIGGER immutable_service_history ON {table}')
