"""Immutable commercial bid breakdowns, evaluations and approved award links."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision='20261125_auction_awards'
down_revision='20261125_auction_actors'
branch_labels=depends_on=None


def upgrade():
    op.create_index('uq_procurement_auction_po','procurement_documents',['company_id','external_key'],unique=True,postgresql_where=sa.text("kind = 'po' AND external_key LIKE 'auction-award:%'"))
    op.add_column('sourcing_auction_bids',sa.Column('breakdown',JSONB(),nullable=False,server_default='{}'))
    def owned():return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
    def fk(name,table,nullable=False):return sa.Column(name,sa.UUID(),sa.ForeignKey(table+'.id'),nullable=nullable)
    op.create_table('sourcing_auction_evaluations',*owned(),fk('auction_id','sourcing_auctions'),sa.Column('revision',sa.Integer(),nullable=False),
        fk('created_by','users'),sa.Column('snapshot',JSONB(),nullable=False))
    op.create_table('sourcing_auction_awards',*owned(),fk('auction_id','sourcing_auctions'),sa.Column('revision',sa.Integer(),nullable=False),
        fk('evaluation_id','sourcing_auction_evaluations'),fk('bid_id','sourcing_auction_bids'),fk('supplier_id','suppliers'),fk('created_by','users'),
        fk('reviewed_by','users',True),fk('purchase_order_id','procurement_documents',True),sa.Column('status',sa.String(30),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('justification',sa.Text(),nullable=False),sa.UniqueConstraint('purchase_order_id'),
        sa.CheckConstraint("status IN ('pending_approval','approved','rejected')",name='ck_auction_award_status'))
    op.create_index('uq_auction_active_award','sourcing_auction_awards',['auction_id','revision'],unique=True,postgresql_where=sa.text("status <> 'rejected'"))
    for table in ('sourcing_auction_evaluations','sourcing_auction_awards'):
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
        op.create_index('ix_'+table+'_auction_id',table,['auction_id'])
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
    op.execute('CREATE TRIGGER auction_evaluation_immutable BEFORE UPDATE OR DELETE ON sourcing_auction_evaluations FOR EACH ROW EXECUTE FUNCTION finance_immutable()')


def downgrade():
    op.drop_index('uq_procurement_auction_po',table_name='procurement_documents')
    op.drop_table('sourcing_auction_awards');op.drop_table('sourcing_auction_evaluations');op.drop_column('sourcing_auction_bids','breakdown')
