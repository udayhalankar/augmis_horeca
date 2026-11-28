"""Store fulfilment promises, approved repeat sources and bounded discovery policy."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261127_es11_20'
down_revision='20261127_location_address'
branch_labels=depends_on=None

def upgrade():
    for table,column in [('commerce_stores','fulfilment'),('products','commerce_policy'),('sales_orders','fulfilment')]:
        op.add_column(table,sa.Column(column,JSONB(),nullable=False,server_default='{}'))
    op.create_table('crm_discovery_policies',sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),primary_key=True),sa.Column('version',sa.Integer(),nullable=False),sa.Column('config',JSONB(),nullable=False))
    op.create_table('procurement_source_agreements',sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('name',sa.String(200),nullable=False),sa.Column('supplier_id',sa.UUID(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('product_id',sa.UUID(),sa.ForeignKey('products.id'),nullable=False),sa.Column('warehouse_id',sa.UUID(),sa.ForeignKey('warehouses.id'),nullable=False),sa.Column('created_by',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('status',sa.String(30),nullable=False),sa.Column('config',JSONB(),nullable=False),sa.CheckConstraint("status IN ('pending_approval','approved','rejected','withdrawn')",name='ck_source_agreement_status'))
    op.create_index('ix_procurement_source_agreements_company_id','procurement_source_agreements',['company_id'])
    for table in ['crm_discovery_policies','procurement_source_agreements']:
        op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')

def downgrade():
    raise RuntimeError('Business evidence is retained. Restore a verified project backup.')
