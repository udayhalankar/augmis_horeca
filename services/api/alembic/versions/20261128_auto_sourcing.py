"""Auto-sourcing policy, batches and sourced storefront lines."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261128_auto_sourcing'
down_revision='20261127_es11_20'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('auto_sourcing_policies',*owned(),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('settings',JSONB(),nullable=False),sa.Column('buyer_id',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('created_by',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('edited_by',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('approved_by',sa.UUID(),sa.ForeignKey('users.id')),sa.Column('approved_at',sa.DateTime(timezone=True)),
        sa.Column('approval_note',sa.Text(),nullable=False,server_default=''),
        sa.UniqueConstraint('company_id'),sa.CheckConstraint("status IN ('draft','approved','suspended')",name='ck_auto_sourcing_policy_status'))
    op.create_table('auto_sourcing_batches',*owned(),
        sa.Column('policy_id',sa.UUID(),sa.ForeignKey('auto_sourcing_policies.id'),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),
        sa.Column('warehouse_id',sa.UUID(),sa.ForeignKey('warehouses.id'),nullable=False),sa.Column('category_id',sa.UUID(),sa.ForeignKey('product_categories.id'),nullable=False),
        sa.Column('requisition_id',sa.UUID(),sa.ForeignKey('procurement_documents.id')),sa.Column('auction_id',sa.UUID(),sa.ForeignKey('sourcing_auctions.id')),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('reschedules',sa.Integer(),nullable=False),sa.Column('slot_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('total_start',sa.Numeric(18,2),nullable=False),sa.Column('detail',JSONB(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.CheckConstraint("status IN ('sourcing','scheduled','rescheduled','escalated','closed','failed')",name='ck_auto_sourcing_batch_status'))
    op.create_table('auto_sourcing_lines',*owned(),
        sa.Column('batch_id',sa.UUID(),sa.ForeignKey('auto_sourcing_batches.id'),nullable=False),sa.Column('order_id',sa.UUID(),sa.ForeignKey('sales_orders.id'),nullable=False),
        sa.Column('order_line_id',sa.UUID(),sa.ForeignKey('sales_order_lines.id'),nullable=False),sa.Column('product_id',sa.UUID(),sa.ForeignKey('products.id'),nullable=False),
        sa.Column('requirement_id',sa.UUID(),sa.ForeignKey('procurement_requirements.id')),sa.Column('base_quantity',sa.Numeric(30,6),nullable=False),
        sa.Column('customer_unit_price',sa.Numeric(30,6),nullable=False),sa.Column('start_unit_price',sa.Numeric(30,6),nullable=False),
        sa.UniqueConstraint('order_line_id'),sa.CheckConstraint('base_quantity > 0',name='ck_auto_sourcing_line_quantity'))
    for table,columns in [('auto_sourcing_policies',['company_id']),('auto_sourcing_batches',['company_id','policy_id','warehouse_id','category_id','auction_id','status']),
            ('auto_sourcing_lines',['company_id','batch_id','order_id','product_id'])]:
        for column in columns:op.create_index(f'ix_{table}_{column}',table,[column])
    for table in ['auto_sourcing_policies','auto_sourcing_batches','auto_sourcing_lines']:
        op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')


def downgrade():
    raise RuntimeError('Business evidence is retained. Restore a verified project backup.')
