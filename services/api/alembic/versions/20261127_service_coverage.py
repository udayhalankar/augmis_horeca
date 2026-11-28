"""Non-inventory service coverage policies for controlled procurement renewals."""
from alembic import op
import sqlalchemy as sa
revision='20261127_service_coverage'
down_revision='20261127_repl_sites'
branch_labels=depends_on=None

def upgrade():
    def fk(name,table,nullable=False):return sa.Column(name,sa.UUID(),sa.ForeignKey(table+'.id'),nullable=nullable)
    op.create_table('service_coverage_policies',sa.Column('id',sa.UUID(),primary_key=True),fk('company_id','companies'),sa.Column('code',sa.String(60),nullable=False),sa.Column('name',sa.String(200),nullable=False),sa.Column('description',sa.Text(),nullable=False),sa.Column('is_active',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),fk('product_id','products'),fk('warehouse_id','warehouses'),fk('buyer_id','users',True),fk('preferred_supplier_id','suppliers',True),fk('last_request_id','procurement_documents',True),sa.Column('quantity',sa.Numeric(24,6),nullable=False),sa.Column('trigger_basis',sa.String(30),nullable=False),sa.Column('covered_until',sa.Date()),sa.Column('first_due_on',sa.Date()),sa.Column('cycle_days',sa.Integer(),nullable=False),sa.Column('remaining_entitlement',sa.Numeric(24,6)),sa.Column('minimum_entitlement',sa.Numeric(24,6),nullable=False),sa.Column('lead_time_days',sa.Integer(),nullable=False),sa.Column('auto_renew',sa.Boolean(),nullable=False),sa.Column('contract_reference',sa.String(160),nullable=False),sa.Column('budget_reference',sa.String(160),nullable=False),sa.Column('purpose',sa.Text(),nullable=False),sa.Column('service_scope',sa.Text(),nullable=False),sa.Column('last_token',sa.String(160),nullable=False),sa.Column('cycle_number',sa.Integer(),nullable=False),sa.UniqueConstraint('company_id','code',name='uq_service_coverage_policies_company_code'),sa.UniqueConstraint('company_id','product_id','warehouse_id'))
    op.create_index('ix_service_coverage_policies_company_id','service_coverage_policies',['company_id'])
    op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON service_coverage_policies FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
    op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON service_coverage_policies FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')

def downgrade():
    raise RuntimeError('Restore the verified project backup rather than deleting retained contract policy history.')
