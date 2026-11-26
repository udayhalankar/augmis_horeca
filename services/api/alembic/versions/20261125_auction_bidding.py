"""Serialized live rounds, immutable bids and durable bid acknowledgements."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision='20261125_auction_bidding'
down_revision='20261125_auction_participants'
branch_labels=depends_on=None


def upgrade():
    def owned():return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
    def fk(name,table):return sa.Column(name,sa.UUID(),sa.ForeignKey(table+'.id'),nullable=False)
    op.create_table('sourcing_auction_rounds',*owned(),fk('auction_id','sourcing_auctions'),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('phase',sa.String(20),nullable=False),sa.Column('sequence',sa.Integer(),nullable=False),sa.Column('closes_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('extensions',sa.Integer(),nullable=False),sa.Column('paused_at',sa.DateTime(timezone=True)),sa.Column('remaining_seconds',sa.Numeric(24,6)),
        sa.Column('outcome',sa.String(60),nullable=False),sa.Column('closed_at',sa.DateTime(timezone=True)),sa.UniqueConstraint('auction_id','revision'),
        sa.CheckConstraint("phase IN ('waiting','live','paused','closed','cancelled','blocked')",name='ck_auction_round_phase'))
    op.create_table('sourcing_auction_bids',*owned(),fk('auction_id','sourcing_auctions'),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('sequence',sa.Integer(),nullable=False),fk('participant_id','sourcing_auction_participants'),fk('supplier_id','suppliers'),fk('actor_id','users'),
        sa.Column('accepted_at',sa.DateTime(timezone=True),nullable=False),sa.Column('prices',JSONB(),nullable=False),sa.Column('total',sa.Numeric(30,2),nullable=False),
        sa.UniqueConstraint('auction_id','revision','sequence'),sa.CheckConstraint('total > 0',name='ck_auction_bid_positive'))
    op.create_table('sourcing_auction_bid_attempts',*owned(),fk('auction_id','sourcing_auctions'),fk('participant_id','sourcing_auction_participants'),fk('actor_id','users'),
        sa.Column('command_id',sa.UUID(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('acknowledgement',JSONB(),nullable=False),
        sa.UniqueConstraint('company_id','actor_id','command_id'))
    for table in ('sourcing_auction_rounds','sourcing_auction_bids','sourcing_auction_bid_attempts'):
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
        op.create_index('ix_'+table+'_auction_id',table,['auction_id'])
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        if table!='sourcing_auction_rounds':op.execute(f'CREATE TRIGGER auction_bid_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION finance_immutable()')


def downgrade():
    for table in ('sourcing_auction_bid_attempts','sourcing_auction_bids','sourcing_auction_rounds'):op.drop_table(table)
