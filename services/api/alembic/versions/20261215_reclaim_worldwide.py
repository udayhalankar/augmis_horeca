"""RECLAIM: people anywhere in the world (international phones and addresses), live photos, HEIC photos converted on upload,
and free-subscription offers for providers."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision='20261215_reclaim_worldwide'
down_revision='20261214_reclaim_service_changes'
branch_labels=depends_on=None


def upgrade():
    op.alter_column('reclaim_accounts','phone',type_=sa.String(16))
    op.alter_column('reclaim_cases','contact_phone',type_=sa.String(16))
    op.execute("UPDATE reclaim_accounts SET phone = '+91' || phone WHERE phone ~ '^[0-9]{10}$'")       # numbers are now stored with the country code
    op.execute("UPDATE reclaim_cases SET contact_phone = '+91' || contact_phone WHERE contact_phone ~ '^[0-9]{10}$'")
    op.add_column('reclaim_accounts',sa.Column('country',sa.String(2),nullable=False,server_default='IN'))
    op.add_column('reclaim_accounts',sa.Column('city_name',sa.String(120),nullable=False,server_default=''))
    op.alter_column('reclaim_accounts','city_id',nullable=True)                                       # people abroad live outside the cities served
    op.alter_column('reclaim_accounts','pincode',type_=sa.String(12))
    op.drop_constraint('ck_reclaim_document_kind','reclaim_documents',type_='check')
    op.create_check_constraint('ck_reclaim_document_kind','reclaim_documents',"kind IN ('selfie','pan','id_proof','qualification','other')")
    op.alter_column('reclaim_settings','subscription_fee',server_default='500')
    op.create_table('reclaim_offers',sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('name',sa.String(120),nullable=False),sa.Column('free_months',sa.Integer,nullable=False),
        sa.Column('max_providers',sa.Integer,nullable=True),sa.Column('starts_on',sa.Date,nullable=False),sa.Column('ends_on',sa.Date,nullable=True),
        sa.Column('is_active',sa.Boolean,nullable=False),sa.Column('version',sa.Integer,nullable=False),
        sa.CheckConstraint('free_months BETWEEN 1 AND 36',name='ck_reclaim_offer_months'),sa.CheckConstraint('max_providers IS NULL OR max_providers > 0',name='ck_reclaim_offer_limit'))
    op.add_column('reclaim_subscriptions',sa.Column('offer_id',UUID(as_uuid=True),sa.ForeignKey('reclaim_offers.id'),nullable=True,index=True))
    op.alter_column('reclaim_subscriptions','recorded_by',nullable=True)                              # an offer applied automatically has no person


def downgrade():
    raise NotImplementedError('Restore from backup.')
