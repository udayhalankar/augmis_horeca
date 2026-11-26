"""Organisation units, positions and retained dated user assignments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision='20261126_organisation'
down_revision='20261125_auction_awards'
branch_labels=depends_on=None


def upgrade():
    def common():return [sa.Column('id',sa.UUID(),primary_key=True),sa.Column('company_id',sa.UUID(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
    def fk(name,table,nullable=False):return sa.Column(name,sa.UUID(),sa.ForeignKey(table+'.id'),nullable=nullable)
    def directory():return [sa.Column('code',sa.String(40),nullable=False),sa.Column('name',sa.String(150),nullable=False),sa.Column('description',sa.Text(),nullable=False),sa.Column('is_active',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.UniqueConstraint('company_id','code')]
    op.create_table('organisation_units',*common(),fk('parent_id','organisation_units',True),*directory(),sa.Column('category',sa.String(30),nullable=False),sa.CheckConstraint('parent_id IS NULL OR parent_id <> id',name='ck_org_unit_parent'))
    op.create_table('organisation_positions',*common(),fk('unit_id','organisation_units'),*directory(),sa.Column('position_type',sa.String(30),nullable=False))
    op.create_index('uq_org_unit_head','organisation_positions',['unit_id'],unique=True,postgresql_where=sa.text("position_type = 'Head' AND is_active"))
    op.create_table('organisation_assignments',*common(),fk('position_id','organisation_positions'),fk('user_id','users'),sa.Column('start_date',sa.Date(),nullable=False),sa.Column('end_date',sa.Date()),sa.Column('notes',sa.Text(),nullable=False),sa.Column('is_cancelled',sa.Boolean(),nullable=False),sa.Column('cancellation_reason',sa.Text(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.CheckConstraint('end_date IS NULL OR end_date >= start_date',name='ck_org_assignment_dates'))
    op.create_table('organisation_commands',*common(),fk('actor_id','users'),sa.Column('command_id',sa.UUID(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('result',JSONB(),nullable=False),sa.UniqueConstraint('company_id','actor_id','command_id'))
    for table in ('organisation_units','organisation_positions','organisation_assignments','organisation_commands'):
        op.create_index('ix_'+table+'_company_id',table,['company_id'])
        op.execute(f'CREATE TRIGGER nexa_retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()')
        if table!='organisation_commands':op.execute(f'CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION nexa_record_change()')
    op.create_index('ix_organisation_positions_unit_id','organisation_positions',['unit_id'])
    op.create_index('ix_organisation_assignments_position_id','organisation_assignments',['position_id'])
    op.execute('CREATE TRIGGER org_command_immutable BEFORE UPDATE OR DELETE ON organisation_commands FOR EACH ROW EXECUTE FUNCTION finance_immutable()')
    # All API writes lock the company before validation. Defensive SQL writes also
    # lock the position and enforce one occupant for inclusive date intervals.
    op.execute('''CREATE FUNCTION nexa_org_assignment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      PERFORM id FROM organisation_positions WHERE id=NEW.position_id FOR UPDATE;
      IF NOT NEW.is_cancelled AND EXISTS (SELECT 1 FROM organisation_assignments a
        WHERE a.position_id=NEW.position_id AND a.id<>NEW.id AND NOT a.is_cancelled
        AND daterange(a.start_date,a.end_date,'[]') && daterange(NEW.start_date,NEW.end_date,'[]'))
      THEN RAISE EXCEPTION 'Position assignment dates overlap' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER org_assignment_overlap BEFORE INSERT OR UPDATE ON organisation_assignments FOR EACH ROW EXECUTE FUNCTION nexa_org_assignment_guard()')


def downgrade():
    op.drop_table('organisation_commands');op.drop_table('organisation_assignments');op.execute('DROP FUNCTION nexa_org_assignment_guard()');op.drop_table('organisation_positions');op.drop_table('organisation_units')
