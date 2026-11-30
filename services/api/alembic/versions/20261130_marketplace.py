"""Customer-created reverse auctions (marketplace): requests, fee/deposit payments and attachments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261130_marketplace'
down_revision='20261129_auto_sourcing_review'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('marketplace_requests',*owned(),
        sa.Column('code',sa.String(60),nullable=False),sa.Column('customer_id',sa.UUID(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('user_id',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('status',sa.String(20),nullable=False),
        sa.Column('category_id',sa.UUID(),sa.ForeignKey('product_categories.id'),nullable=False),sa.Column('category_path',JSONB(),nullable=False),
        sa.Column('product_id',sa.UUID(),sa.ForeignKey('products.id')),sa.Column('item',JSONB(),nullable=False),
        sa.Column('quantity',sa.Numeric(18,4),nullable=False),sa.Column('uom_id',sa.UUID(),sa.ForeignKey('uoms.id'),nullable=False),
        sa.Column('delivery_address',JSONB(),nullable=False),sa.Column('delivery_area',sa.String(200),nullable=False),sa.Column('required_on',sa.Date(),nullable=False),
        sa.Column('budget',sa.Numeric(18,2),nullable=False),sa.Column('step_percent',sa.Numeric(7,4),nullable=False),sa.Column('floor_percent',sa.Numeric(7,4),nullable=False),
        sa.Column('opens_at',sa.DateTime(timezone=True),nullable=False),sa.Column('closes_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('published_at',sa.DateTime(timezone=True)),sa.Column('detail',JSONB(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.UniqueConstraint('company_id','code'),
        sa.CheckConstraint("status IN ('awaiting_fee','published','cancelled')",name='ck_marketplace_request_status'),
        sa.CheckConstraint('quantity > 0',name='ck_marketplace_request_quantity'),sa.CheckConstraint('budget > 0',name='ck_marketplace_request_budget'),
        sa.CheckConstraint('closes_at > opens_at',name='ck_marketplace_request_window'))
    op.create_table('marketplace_payments',*owned(),
        sa.Column('request_id',sa.UUID(),sa.ForeignKey('marketplace_requests.id'),nullable=False),sa.Column('kind',sa.String(30),nullable=False),
        sa.Column('payer_id',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('supplier_id',sa.UUID(),sa.ForeignKey('suppliers.id')),
        sa.Column('amount',sa.Numeric(18,2),nullable=False),sa.Column('gst_included',sa.Numeric(18,2),nullable=False),sa.Column('status',sa.String(20),nullable=False),
        sa.Column('provider',sa.String(20),nullable=False),sa.Column('provider_order_id',sa.String(80),nullable=False),sa.Column('provider_payment_id',sa.String(80),nullable=False),
        sa.Column('refunded_amount',sa.Numeric(18,2),nullable=False),sa.Column('paid_at',sa.DateTime(timezone=True)),
        sa.Column('detail',JSONB(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.CheckConstraint("kind IN ('customer_fee','supplier_deposit')",name='ck_marketplace_payment_kind'),
        sa.CheckConstraint("status IN ('created','paid','failed','cancelled','held','refunded','released','forfeited')",name='ck_marketplace_payment_status'),
        sa.CheckConstraint("provider IN ('simulator','razorpay')",name='ck_marketplace_payment_provider'),
        sa.CheckConstraint('amount > 0',name='ck_marketplace_payment_amount'))
    op.create_table('marketplace_files',*owned(),
        sa.Column('request_id',sa.UUID(),sa.ForeignKey('marketplace_requests.id'),nullable=False),sa.Column('filename',sa.String(200),nullable=False),
        sa.Column('content_type',sa.String(80),nullable=False),sa.Column('size_bytes',sa.Integer(),nullable=False),
        sa.Column('storage_key',sa.String(80),nullable=False),sa.Column('sha256',sa.String(64),nullable=False))
    for table,columns in [('marketplace_requests',['company_id','customer_id','user_id','status','category_id']),
            ('marketplace_payments',['company_id','request_id','payer_id','status']),('marketplace_files',['company_id','request_id'])]:
        for column in columns:op.create_index(f'ix_{table}_{column}',table,[column])
    for table in ['marketplace_requests','marketplace_payments','marketplace_files']:
        op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')


def downgrade():
    raise RuntimeError('Business evidence is retained. Restore a verified project backup.')
