"""Protect procurement decision and receipt evidence from rewriting.

Revision ID: c98e4c1a8200
Revises: b9d5f9861360
"""
from alembic import op
revision = 'c98e4c1a8200'
down_revision = 'b9d5f9861360'
branch_labels = None
depends_on = None

def upgrade():
    op.execute('''CREATE FUNCTION procurement_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Procurement evidence is append-only; record a new revision or compensating event'; END $$''')
    op.execute('''CREATE TRIGGER procurement_event_immutable BEFORE UPDATE OR DELETE ON procurement_events
        FOR EACH ROW EXECUTE FUNCTION procurement_event_immutable()''')

def downgrade():
    op.execute('DROP TRIGGER procurement_event_immutable ON procurement_events')
    op.execute('DROP FUNCTION procurement_event_immutable()')
