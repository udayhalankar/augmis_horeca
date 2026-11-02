"""Append-only migration evidence and source links."""
from alembic import op
revision='20261031_migration_audit'
down_revision='e4e6de11c88b'
branch_labels=None
depends_on=None
def upgrade():
    op.execute("""CREATE FUNCTION migration_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Migration evidence is immutable; use a new batch or correcting business transaction'; END $$;
    CREATE TRIGGER migration_event_immutable BEFORE UPDATE OR DELETE ON migration_events FOR EACH ROW EXECUTE FUNCTION migration_immutable();
    CREATE TRIGGER migration_link_immutable BEFORE UPDATE OR DELETE ON migration_source_links FOR EACH ROW EXECUTE FUNCTION migration_immutable();
    CREATE FUNCTION migration_project_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN IF TG_OP='DELETE' OR OLD.status='completed' THEN RAISE EXCEPTION 'Completed opening migrations are immutable'; END IF; RETURN NEW; END $$;
    CREATE TRIGGER migration_project_immutable BEFORE UPDATE OR DELETE ON migration_projects FOR EACH ROW EXECUTE FUNCTION migration_project_guard();""")
def downgrade():
    op.execute('DROP TRIGGER migration_project_immutable ON migration_projects; DROP FUNCTION migration_project_guard(); DROP TRIGGER migration_link_immutable ON migration_source_links; DROP TRIGGER migration_event_immutable ON migration_events; DROP FUNCTION migration_immutable();')
