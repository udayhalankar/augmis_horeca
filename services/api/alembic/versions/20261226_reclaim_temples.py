"""RECLAIM: temples and other places of worship in India (hand-checked major temples, Wikidata, OpenStreetMap), searchable by name;
'temple' becomes a kind of place.

Revision ID: 20261226_reclaim_temples
Revises: 20261225_reclaim_localities
"""
import gzip
from pathlib import Path
import sqlalchemy as sa
from alembic import op

revision = '20261226_reclaim_temples'
down_revision = '20261225_reclaim_localities'
branch_labels = None
depends_on = None
DATA = Path(__file__).resolve().parents[2] / 'app' / 'reclaim' / 'data' / 'india_temples.tsv.gz'


def upgrade():
    table = op.create_table('reclaim_temples',
        sa.Column('id', sa.Integer, primary_key=True), sa.Column('name', sa.String(160), nullable=False), sa.Column('aliases', sa.Text, nullable=False),
        sa.Column('find', sa.Text, nullable=False), sa.Column('near', sa.String(120), nullable=False), sa.Column('district', sa.String(80), nullable=False),
        sa.Column('state', sa.String(80), nullable=False), sa.Column('latitude', sa.Numeric(8, 5), nullable=False), sa.Column('longitude', sa.Numeric(8, 5), nullable=False),
        sa.Column('religion', sa.String(12), nullable=False), sa.Column('source', sa.String(40), nullable=False), sa.Column('fame', sa.Integer, nullable=False),
        sa.Column('grp', sa.String(30), nullable=False))
    rows = []
    with gzip.open(DATA, 'rt', encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip(): continue
            name, aliases, near, district, state, lat, lng, religion, source, fame, grp = line.rstrip('\n').split('\t')
            rows.append({'name': name[:160], 'aliases': aliases, 'find': ';'.join([name, *aliases.split(';')]).lower(), 'near': near[:120], 'district': district,
                         'state': state, 'latitude': lat, 'longitude': lng, 'religion': religion, 'source': source[:40], 'fame': int(fame), 'grp': grp[:30]})
            if len(rows) == 5000: op.bulk_insert(table, rows); rows = []
    if rows: op.bulk_insert(table, rows)
    op.execute('CREATE INDEX ix_reclaim_temple_name ON reclaim_temples (lower(name) text_pattern_ops)')
    op.add_column('reclaim_cities', sa.Column('temple_id', sa.Integer, nullable=True))
    op.execute('CREATE UNIQUE INDEX uq_reclaim_place_temple ON reclaim_cities (company_id, temple_id) WHERE temple_id IS NOT NULL')
    op.drop_constraint('ck_reclaim_place_kind', 'reclaim_cities', type_='check')
    op.create_check_constraint('ck_reclaim_place_kind', 'reclaim_cities', "kind IN ('city','town','area','temple')")


def downgrade():
    op.execute("UPDATE reclaim_cities SET kind = 'area' WHERE kind = 'temple'")
    op.drop_constraint('ck_reclaim_place_kind', 'reclaim_cities', type_='check')
    op.create_check_constraint('ck_reclaim_place_kind', 'reclaim_cities', "kind IN ('city','town','area')")
    op.execute('DROP INDEX IF EXISTS uq_reclaim_place_temple')
    op.drop_column('reclaim_cities', 'temple_id')
    op.drop_table('reclaim_temples')
