"""Load pincode areas (boundary, population, neighbours) from the GeoJSON made by tools/geodata/pincode_population.py.

    python -m app.market_data.load_areas <pincode-areas.geojson>

Loading again replaces the figures for every pincode in the file."""
import json
import sys
from sqlalchemy.dialects.postgresql import insert
from app.db.models import utcnow
from app.db.session import SessionLocal
from .models import PincodeArea

COLUMNS = ('offices', 'district', 'state', 'population', 'population_year', 'area_km2', 'latitude', 'longitude', 'neighbours', 'boundary', 'approximate', 'updated_at')


def rows(collection: dict):
    year = int(collection.get('metadata', {}).get('population_year') or 2026)
    now = utcnow()
    for f in collection['features']:
        p = f['properties']
        yield {'pincode': p['pincode'], 'offices': p.get('offices') or [], 'district': (p.get('district') or '')[:100].title(),
               'state': (p.get('state') or '')[:100].title(), 'population': max(int(p.get('population') or 0), 0), 'population_year': year,
               'area_km2': float(p.get('area_km2') or 0), 'latitude': float(p['lat']), 'longitude': float(p['lon']),
               'neighbours': p.get('neighbours') or [], 'boundary': f['geometry'], 'approximate': bool(p.get('approximate')), 'updated_at': now}


def load(path: str) -> int:
    with open(path, encoding='utf-8') as fh:
        collection = json.load(fh)
    batch, saved = [], 0
    with SessionLocal() as db:
        def flush():
            nonlocal saved
            stmt = insert(PincodeArea).values(batch)
            db.execute(stmt.on_conflict_do_update(index_elements=['pincode'], set_={c: stmt.excluded[c] for c in COLUMNS}))
            saved += len(batch)
            batch.clear()
        for r in rows(collection):
            batch.append(r)
            if len(batch) >= 500:
                flush()
        if batch:
            flush()
        db.commit()
    return saved


if __name__ == '__main__':
    print(f'Loaded {load(sys.argv[1])} pincode areas.')
