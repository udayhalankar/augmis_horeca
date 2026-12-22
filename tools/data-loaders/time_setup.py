import os, time, sys
sys.path.insert(0, '.')
from app.core.config import get_settings
s = get_settings()
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
env = dict(l.split('=',1) for l in open('../../.env', encoding='utf-8-sig').read().splitlines() if '=' in l and not l.startswith('#'))
eng = create_engine(env['TEST_DATABASE_URL'].strip().strip('\'"'))
from app.reclaim import service as v, models as m
with Session(eng) as db:
    rows = db.execute(text("select company_id, places_version from reclaim_settings")).all(); print('settings', rows)
    print('cities per company', db.execute(text("select company_id, count(*) from reclaim_cities group by 1")).all())
    for cid, _ in rows:
        t = time.time(); out = v.setup_out(db, cid); print(cid, 'setup_out', round(time.time() - t, 2), 's', len(out.get('cities', [])))
    db.rollback()
