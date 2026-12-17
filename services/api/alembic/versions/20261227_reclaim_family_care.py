"""RECLAIM family care: a police verification document that staff check before a provider sees family care requests;
family care requests say the kind of place, when the care starts and ends, and the person's special needs.

Revision ID: 20261227_reclaim_family_care
Revises: 20261226_reclaim_temples
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '20261227_reclaim_family_care'
down_revision = '20261226_reclaim_temples'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('ck_reclaim_document_kind', 'reclaim_documents', type_='check')
    op.create_check_constraint('ck_reclaim_document_kind', 'reclaim_documents', "kind IN ('selfie','pan','id_proof','qualification','police','other')")
    op.add_column('reclaim_accounts', sa.Column('police_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reclaim_cases', sa.Column('place_type', sa.String(20), nullable=False, server_default=''))
    op.add_column('reclaim_cases', sa.Column('starts_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reclaim_cases', sa.Column('ends_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reclaim_cases', sa.Column('needs', JSONB, nullable=False, server_default='[]'))
    op.add_column('reclaim_cases', sa.Column('needs_note', sa.Text, nullable=False, server_default=''))


def downgrade():
    for column in ('needs_note', 'needs', 'ends_at', 'starts_at', 'place_type'): op.drop_column('reclaim_cases', column)
    op.drop_column('reclaim_accounts', 'police_checked_at')
    op.execute("DELETE FROM reclaim_documents WHERE kind = 'police'")
    op.drop_constraint('ck_reclaim_document_kind', 'reclaim_documents', type_='check')
    op.create_check_constraint('ck_reclaim_document_kind', 'reclaim_documents', "kind IN ('selfie','pan','id_proof','qualification','other')")
