"""Change history for every business table, and places are archived instead of deleted.

The security-controls migration (20261123) gave each company table that existed then an automatic change history
(trigger nexa_changes -> audit_events). Tables added since (places, territories, supplier finder, competitor watch,
SevaSutra and a few more) had none. This adds it to every company table that lacks it.

Left out on purpose:
- audit_events (the history itself) and roles (audited by the application);
- reclaim_phone_codes: short-lived phone sign-in codes. Its code_hash is a hash of a 6-digit code, which is easy to
  reverse, so it must not be copied into the permanent history.

market_outlets holds hundreds of thousands of places loaded from public files: creating one is recorded only when it
is added by hand (manual_edit); every change and archive is recorded. Places get is_active, and like the older
business tables they can no longer be deleted (nexa_retain): Delete on the Places page archives them.

Revision ID: 20270109_audit_all_tables
Revises: 20270108_outlet_star_class
"""
from alembic import op
import sqlalchemy as sa

revision = '20270109_audit_all_tables'
down_revision = '20270108_outlet_star_class'
branch_labels = None
depends_on = None

SKIP = ('audit_events', 'roles', 'reclaim_phone_codes')


def upgrade():
    op.add_column('market_outlets', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute(f"""
    DO $$ DECLARE item record; BEGIN
      FOR item IN SELECT DISTINCT c.table_name FROM information_schema.columns c
        WHERE c.table_schema='public' AND c.column_name='company_id' AND c.table_name NOT IN {SKIP!r}
          AND EXISTS(SELECT 1 FROM information_schema.columns d WHERE d.table_schema='public' AND d.table_name=c.table_name AND d.column_name='id')
          AND NOT EXISTS(SELECT 1 FROM information_schema.triggers t WHERE t.event_object_schema='public' AND t.event_object_table=c.table_name
                         AND t.trigger_name IN ('nexa_changes', 'nexa_changes_manual'))
      LOOP
        IF item.table_name = 'market_outlets' THEN
          EXECUTE 'CREATE TRIGGER nexa_changes AFTER UPDATE OR DELETE ON market_outlets FOR EACH ROW EXECUTE FUNCTION nexa_record_change()';
          EXECUTE 'CREATE TRIGGER nexa_changes_manual AFTER INSERT ON market_outlets FOR EACH ROW WHEN (NEW.manual_edit) EXECUTE FUNCTION nexa_record_change()';
        ELSE
          EXECUTE format('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION nexa_record_change()', item.table_name);
        END IF;
      END LOOP;
    END $$;
    CREATE TRIGGER nexa_retain BEFORE DELETE ON market_outlets FOR EACH ROW EXECUTE FUNCTION nexa_no_delete();
    """)


def downgrade():
    # Removing the history triggers again would silently stop recording changes, so only the places changes are undone.
    op.execute('DROP TRIGGER IF EXISTS nexa_retain ON market_outlets')
    op.execute('DROP TRIGGER IF EXISTS nexa_changes_manual ON market_outlets')
    op.drop_column('market_outlets', 'is_active')
