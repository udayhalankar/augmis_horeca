"""Operational projections, measured capacity and immutable location selections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='20261127_operations_maps'
down_revision='20261127_service_coverage'
branch_labels=depends_on=None

def upgrade():
    for table,column in [('warehouses','operating_window'),('warehouse_bins','storage'),('products','storage_profile')]:
        op.add_column(table,sa.Column(column,JSONB(),nullable=False,server_default='{}'))
    def owned():
        return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
    op.create_table('location_selections',*owned(),sa.Column('actor_id',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('latitude',sa.Float()),sa.Column('longitude',sa.Float()),sa.Column('address',sa.Text(),nullable=False),sa.Column('source',sa.String(30),nullable=False),sa.Column('accuracy_m',sa.Float()),sa.Column('reason',sa.Text(),nullable=False),sa.Column('provider_reference',sa.String(200),nullable=False),sa.CheckConstraint('(latitude IS NULL AND longitude IS NULL) OR (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180 AND latitude IS NOT NULL AND longitude IS NOT NULL)',name='ck_location_coordinate_pair'))
    for table in ['crm_prospects','crm_customer_locations']:
        op.add_column(table,sa.Column('location_id',sa.UUID(),sa.ForeignKey('location_selections.id')))
    op.create_table('map_search_cache',sa.Column('key',sa.String(64),primary_key=True),sa.Column('results',JSONB(),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('map_search_gate',sa.Column('key',sa.String(30),primary_key=True),sa.Column('next_allowed_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('operations_policies',sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),primary_key=True),sa.Column('version',sa.Integer(),nullable=False),sa.Column('data',JSONB(),nullable=False))
    op.create_table('storage_capacity_reservations',*owned(),sa.Column('bin_id',sa.UUID(),sa.ForeignKey('warehouse_bins.id'),nullable=False),sa.Column('product_id',sa.UUID(),sa.ForeignKey('products.id'),nullable=False),sa.Column('quantity',sa.Numeric(30,6),nullable=False),sa.Column('consumed',sa.Numeric(30,6),nullable=False),sa.Column('source_kind',sa.String(30),nullable=False),sa.Column('source_id',sa.UUID(),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('created_by',sa.UUID(),sa.ForeignKey('users.id'),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('note',sa.Text(),nullable=False),sa.CheckConstraint('quantity > 0 AND consumed >= 0 AND consumed <= quantity',name='ck_storage_reserved_quantity'))
    for table in ['storage_capacity_reservations','location_selections']:
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
    op.create_index('ix_storage_capacity_reservations_bin_id','storage_capacity_reservations',['bin_id'])
    for table in ['storage_capacity_reservations','location_selections','operations_policies']:
        op.execute('CREATE TRIGGER nexa_retain BEFORE DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        op.execute('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON '+table+' FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.execute("CREATE TRIGGER nexa_location_immutable BEFORE UPDATE ON location_selections FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()")

def downgrade():
    raise RuntimeError('Restore the verified project backup; location and capacity history are retained.')
