"""Reverse auction foundation, immutable revisions and audit controls."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '20261124_auction_foundation'
down_revision = '5bae99d4e521'
branch_labels = depends_on = None


def owned():
    return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def person(name, nullable=False): return sa.Column(name,sa.UUID(),sa.ForeignKey('users.id'),nullable=nullable)


def upgrade():
    op.create_table('sourcing_auctions',*owned(),sa.Column('code',sa.String(60),nullable=False),sa.Column('title',sa.String(200),nullable=False),
        sa.Column('status',sa.String(30),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('source_id',sa.UUID(),sa.ForeignKey('procurement_documents.id'),nullable=False),
        sa.Column('requisition_id',sa.UUID(),sa.ForeignKey('procurement_documents.id'),nullable=False),
        person('created_by'),person('owner_id'),person('edited_by'),person('submitted_by',True),person('approved_by',True),
        sa.Column('config',JSONB(),nullable=False),sa.UniqueConstraint('company_id','code'),
        sa.CheckConstraint("status IN ('draft','pending_approval','approved','scheduled','live','closed','evaluation','awarded','cancelled','rejected')",name='ck_auction_status'))
    op.create_index('uq_auction_active_requisition','sourcing_auctions',['company_id','requisition_id'],unique=True,
        postgresql_where=sa.text("status NOT IN ('cancelled','rejected')"))
    op.create_index('ix_sourcing_auctions_status','sourcing_auctions',['status'])
    op.create_index('ix_sourcing_auctions_requisition_id','sourcing_auctions',['requisition_id'])
    op.create_table('sourcing_auction_snapshots',*owned(),
        sa.Column('auction_id',sa.UUID(),sa.ForeignKey('sourcing_auctions.id'),nullable=False),
        sa.Column('revision',sa.Integer(),nullable=False),sa.Column('stage',sa.String(20),nullable=False),person('actor_id'),
        sa.Column('data',JSONB(),nullable=False),sa.UniqueConstraint('auction_id','revision','stage'))
    op.create_table('sourcing_auction_events',*owned(),
        sa.Column('auction_id',sa.UUID(),sa.ForeignKey('sourcing_auctions.id'),nullable=False),person('actor_id'),
        sa.Column('revision',sa.Integer(),nullable=False),sa.Column('action',sa.String(40),nullable=False),sa.Column('note',sa.Text(),nullable=False))
    for table in ('sourcing_auctions','sourcing_auction_snapshots','sourcing_auction_events'):
        op.create_index(f'ix_{table}_company_id',table,['company_id'])
        if table != 'sourcing_auctions':
            op.create_index(f'ix_{table}_auction_id',table,['auction_id'])
            op.execute(f'CREATE TRIGGER auction_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION finance_immutable()')
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
    op.execute("""CREATE FUNCTION nexa_auction_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.source_id IS DISTINCT FROM NEW.source_id OR OLD.requisition_id IS DISTINCT FROM NEW.requisition_id
             OR (OLD.status <> 'draft' AND (OLD.config IS DISTINCT FROM NEW.config OR OLD.title IS DISTINCT FROM NEW.title OR OLD.owner_id IS DISTINCT FROM NEW.owner_id)) THEN
            RAISE EXCEPTION 'Frozen auction configuration requires a controlled revision';
          END IF;
          RETURN NEW;
        END $$""")
    op.execute('CREATE TRIGGER auction_frozen BEFORE UPDATE ON sourcing_auctions FOR EACH ROW EXECUTE FUNCTION nexa_auction_frozen()')


def downgrade():
    for table in ('sourcing_auction_events','sourcing_auction_snapshots','sourcing_auctions'): op.drop_table(table)
    op.execute('DROP FUNCTION nexa_auction_frozen()')
