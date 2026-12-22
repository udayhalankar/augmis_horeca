import sys, time; sys.path.insert(0, '.'); sys.stdout.reconfigure(encoding='utf-8')
from sqlalchemy import select
from app.db.session import SessionLocal
from app.reclaim import service as v, models as m
db = SessionLocal()
cid = db.scalar(select(m.Settings.company_id).limit(1))
for q in ('siddhivinayak', 'ambabai', 'hanuman pune', 'trimbak', 'golden temple', 'dagdusheth', 'jyotirlinga', 'andheri'):
    t = time.time(); r = v.search_places(db, cid, q)
    print(f'{q!r} {time.time()-t:.2f}s', [(x['type'][0], x['name'], x.get('near') or x.get('pincode')) for x in r[:4]])
t = db.scalar(select(m.Temple).where(m.Temple.name == 'Trimbakeshwar Jyotirlinga'))
row = v.adopt_temple(db, cid, t.id); print(v.place_row(db, row)); print(v.adopt_temple(db, cid, t.id).id == row.id)
db.rollback()
