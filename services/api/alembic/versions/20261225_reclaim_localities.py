"""RECLAIM: every area of India by post office (India Post directory via GeoNames), searchable by name or PIN.

Revision ID: 20261225_reclaim_localities
Revises: 20261224_reclaim_india_places
"""
import gzip
from pathlib import Path
import sqlalchemy as sa
from alembic import op

revision = '20261225_reclaim_localities'
down_revision = '20261224_reclaim_india_places'
branch_labels = None
depends_on = None
DATA = Path(__file__).resolve().parents[2] / 'app' / 'reclaim' / 'data' / 'india_localities.tsv.gz'


def upgrade():
    table = op.create_table('reclaim_localities',
        sa.Column('id', sa.Integer, primary_key=True), sa.Column('name', sa.String(120), nullable=False), sa.Column('pincode', sa.String(6), nullable=False),
        sa.Column('district', sa.String(80), nullable=False), sa.Column('state', sa.String(80), nullable=False),
        sa.Column('latitude', sa.Numeric(8, 5), nullable=False), sa.Column('longitude', sa.Numeric(8, 5), nullable=False), sa.Column('accuracy', sa.Integer, nullable=False))
    op.add_column('reclaim_cities', sa.Column('pincode', sa.String(6), nullable=False, server_default=''))
    rows = []
    with gzip.open(DATA, 'rt', encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'): continue
            name, pin, district, state, lat, lng, acc = line.rstrip('\n').split('\t')
            rows.append({'name': name, 'pincode': pin, 'district': district, 'state': state, 'latitude': lat, 'longitude': lng, 'accuracy': int(acc)})
            if len(rows) == 5000: op.bulk_insert(table, rows); rows = []
    if rows: op.bulk_insert(table, rows)
    op.execute('CREATE INDEX ix_reclaim_locality_name ON reclaim_localities (lower(name) text_pattern_ops)')
    op.create_index('ix_reclaim_locality_pin', 'reclaim_localities', ['pincode'])


def downgrade():
    op.drop_column('reclaim_cities', 'pincode')
    op.drop_table('reclaim_localities')
