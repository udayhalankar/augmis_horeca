"""Catalogue classification, replenishment and controlled ad hoc procurement."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261127_es01_05'
down_revision='20261126_organisation'
branch_labels=depends_on=None


def common():
    return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
def directory(table):
    return [sa.Column('code',sa.String(60),nullable=False),sa.Column('name',sa.String(200),nullable=False),sa.Column('description',sa.Text(),nullable=False),sa.Column('is_active',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','code',name='uq_'+table+'_company_code')]
def replenishment():
    return [sa.Column('auto_replenish',sa.Boolean(),nullable=False,server_default='false'),sa.Column('target_stock',sa.Numeric(24,6),nullable=False,server_default='0'),sa.Column('purchase_pack',sa.Numeric(24,6),nullable=False,server_default='1'),sa.Column('minimum_purchase',sa.Numeric(24,6),nullable=False,server_default='1'),sa.Column('lead_time_days',sa.Integer(),nullable=False,server_default='0'),sa.Column('buyer_id',sa.UUID(),sa.ForeignKey('users.id')),sa.Column('preferred_supplier_id',sa.UUID(),sa.ForeignKey('suppliers.id')),sa.Column('supplier_required',sa.Boolean(),nullable=False,server_default='false')]
def fk(name,table):return sa.Column(name,sa.UUID(),sa.ForeignKey(table+'.id'),nullable=False)


def upgrade():
    op.create_table('product_families',*common(),*directory('product_families'))
    for column in replenishment()+[
        sa.Column('item_type',sa.String(30),nullable=False,server_default='stock_goods'),
        sa.Column('in_catalogue',sa.Boolean(),nullable=False,server_default='true'),
        sa.Column('catalogue_status',sa.String(20),nullable=False,server_default='approved'),
        sa.Column('procurement_eligible',sa.Boolean(),nullable=False,server_default='true'),
        sa.Column('sales_eligible',sa.Boolean(),nullable=False,server_default='true'),
        sa.Column('family_id',sa.UUID(),sa.ForeignKey('product_families.id')),
        sa.Column('variant_description',sa.String(500),nullable=False,server_default='')]:op.add_column('products',column)
    op.create_table('replenishment_policies',*common(),*directory('replenishment_policies'),*replenishment(),fk('product_id','products'),fk('warehouse_id','warehouses'),sa.Column('reorder_level',sa.Numeric(24,6),nullable=False),sa.Column('safety_stock',sa.Numeric(24,6),nullable=False),sa.UniqueConstraint('company_id','product_id','warehouse_id'))
    op.alter_column('procurement_requirements','product_id',nullable=True)
    op.alter_column('procurement_lines','product_id',nullable=True)
    op.add_column('procurement_requirements',sa.Column('data',JSONB(),nullable=False,server_default='{}'))
    op.create_table('replenishment_evaluations',*common(),fk('product_id','products'),fk('warehouse_id','warehouses'),sa.Column('state',sa.String(30),nullable=False),sa.Column('reason',sa.Text(),nullable=False),sa.Column('evidence',JSONB(),nullable=False),sa.Column('evaluated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','product_id','warehouse_id'))
    op.create_table('procurement_nonstock_acceptances',*common(),fk('po_line_id','procurement_lines'),sa.Column('quantity',sa.Numeric(30,6),nullable=False),fk('accepted_by','users'),sa.Column('evidence',sa.Text(),nullable=False),sa.Column('accepted_on',sa.Date(),nullable=False),sa.CheckConstraint('quantity > 0',name='ck_nonstock_acceptance_quantity'))
    for table in ('product_families','replenishment_policies','replenishment_evaluations','procurement_nonstock_acceptances'):
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.execute('CREATE TRIGGER nonstock_acceptance_immutable BEFORE UPDATE OR DELETE ON procurement_nonstock_acceptances FOR EACH ROW EXECUTE FUNCTION finance_immutable()')


def downgrade():
    raise RuntimeError('Restore the verified pre-migration backup rather than deleting retained business history.')
