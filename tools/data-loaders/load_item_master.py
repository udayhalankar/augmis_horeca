"""Load docs/item-master into the dev demo company: categories, units, then the catalogue CSV (as drafts)."""
import csv, time, uuid
from pathlib import Path
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import Company, User
from app.masters import models as master
from app.services.access import permission_codes
from app.commerce.catalog_import import run_import

ROOT = Path('../../docs/item-master')
db = SessionLocal()
c = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
owner = next(u for u in db.scalars(select(User).where(User.company_id == c.id, User.is_active.is_(True))) if 'platform.owner.manage' in permission_codes(u))
units = {u.code for u in db.scalars(select(master.Uom).where(master.Uom.company_id == c.id))}
for code, name in (('EA', 'Each'), ('PACK', 'Pack')):
    if code not in units:
        db.add(master.Uom(company_id=c.id, code=code, name=name)); print('added unit', code)
have = {x.code: x for x in db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == c.id))}
added = 0
for r in csv.DictReader(open(ROOT / 'product-categories.csv', encoding='utf-8')):
    if r['code'] in have:
        continue
    x = master.ProductCategory(company_id=c.id, code=r['code'], name=r['name'], parent_id=have[r['parent_code']].id if r['parent_code'] else None)
    db.add(x); db.flush(); have[r['code']] = x; added += 1
db.commit(); print('categories added', added)
t = time.time()
out = run_import(db, owner, str(uuid.uuid4()), (ROOT / 'catalogue-import.csv').read_bytes())
print(round(time.time() - t), 's', out['created'], 'errors', out['errors'][:5], 'skipped', len(out['skipped']), out['skipped'][:3])
