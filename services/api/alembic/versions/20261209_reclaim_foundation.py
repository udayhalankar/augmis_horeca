"""RECLAIM foundation: settings, pilot services and cities."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261209_reclaim_foundation'
down_revision='20261208_supplier_finder'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('reclaim_settings',sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),primary_key=True),
        sa.Column('is_open',sa.Boolean,nullable=False),sa.Column('commission_percent',sa.Numeric(5,2),nullable=False),sa.Column('review_days',sa.Integer,nullable=False),
        sa.Column('reminder_days',JSONB,nullable=False),sa.Column('provider_response_hours',sa.Integer,nullable=False),sa.Column('version',sa.Integer,nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint('commission_percent BETWEEN 0 AND 50',name='ck_reclaim_commission'),
        sa.CheckConstraint('review_days BETWEEN 2 AND 30',name='ck_reclaim_review_days'),
        sa.CheckConstraint('provider_response_hours BETWEEN 1 AND 168',name='ck_reclaim_provider_hours'))
    op.create_table('reclaim_services',*owned(),sa.Column('code',sa.String(40),nullable=False),sa.Column('name',sa.String(120),nullable=False),
        sa.Column('description',sa.Text,nullable=False),sa.Column('rules',JSONB,nullable=False),sa.Column('is_active',sa.Boolean,nullable=False),
        sa.Column('version',sa.Integer,nullable=False),sa.UniqueConstraint('company_id','code',name='uq_reclaim_service_code'))
    op.create_index('ix_reclaim_services_company_id','reclaim_services',['company_id'])
    op.create_table('reclaim_cities',*owned(),sa.Column('name',sa.String(120),nullable=False),sa.Column('state',sa.String(80),nullable=False),
        sa.Column('aliases',JSONB,nullable=False),sa.Column('latitude',sa.Numeric(8,5),nullable=False),sa.Column('longitude',sa.Numeric(8,5),nullable=False),
        sa.Column('is_active',sa.Boolean,nullable=False),sa.Column('version',sa.Integer,nullable=False),
        sa.CheckConstraint('latitude BETWEEN 6 AND 38 AND longitude BETWEEN 68 AND 98',name='ck_reclaim_city_india'))
    op.create_index('ix_reclaim_cities_company_id','reclaim_cities',['company_id'])
    op.create_index('uq_reclaim_city_name','reclaim_cities',['company_id',sa.text('lower(name)'),sa.text('lower(state)')],unique=True)


def downgrade():
    for t in ('reclaim_cities','reclaim_services','reclaim_settings'): op.drop_table(t)
