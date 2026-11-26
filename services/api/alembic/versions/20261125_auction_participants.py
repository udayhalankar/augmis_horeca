"""Revision-bound supplier invitations and clarifications."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision='20261125_auction_participants'
down_revision='20261124_auction_notices'
branch_labels=depends_on=None


def upgrade():
    def base():
        return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
    def fk(name,target):return sa.Column(name,sa.UUID(),sa.ForeignKey(target+'.id'),nullable=False)
    op.create_table('sourcing_auction_participants',*base(),fk('auction_id','sourcing_auctions'),sa.Column('revision',sa.Integer(),nullable=False),
        fk('supplier_id','suppliers'),fk('contact_id','users'),fk('invited_by','users'),sa.Column('qualification',sa.String(20),nullable=False),
        sa.Column('participation',sa.String(20),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('evidence',JSONB(),nullable=False),sa.Column('acceptance',JSONB(),nullable=False),sa.UniqueConstraint('auction_id','revision','contact_id'),
        sa.CheckConstraint("qualification IN ('pending','qualified','rejected')",name='ck_auction_qualification'),
        sa.CheckConstraint("participation IN ('invited','confirmed','declined','revoked')",name='ck_auction_participation'))
    op.create_table('sourcing_auction_questions',*base(),fk('auction_id','sourcing_auctions'),fk('participant_id','sourcing_auction_participants'),
        sa.Column('revision',sa.Integer(),nullable=False),sa.Column('question',sa.Text(),nullable=False),sa.Column('answer',sa.Text(),nullable=False),
        sa.Column('answered_by',sa.UUID(),sa.ForeignKey('users.id')),sa.Column('version',sa.Integer(),nullable=False))
    for table in ('sourcing_auction_participants','sourcing_auction_questions'):
        op.create_index('ix_'+table+'_auction_id',table,['auction_id'])
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
        op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')


def downgrade():
    op.drop_table('sourcing_auction_questions')
    op.drop_table('sourcing_auction_participants')
