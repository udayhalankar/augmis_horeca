"""Load indiarestros city CSVs through the market-data upload's own save code (upsert on the place id, so no duplicates)."""
import csv, glob, sys, time
from sqlalchemy import select, text
from app.db.session import SessionLocal
from app.db.models import Company, User
from app.market_data.routes import OutletBatch, save_outlets
from app.market_data.pincodes import fill_missing

db = SessionLocal()
company = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
owner = next(u for u in db.scalars(select(User).where(User.company_id == company.id, User.is_active.is_(True))) if 'platform.owner.manage' in __import__('app.services.access', fromlist=['x']).permission_codes(u))
before = db.execute(text('select count(*) from market_outlets where company_id=:c'), {'c': company.id}).scalar()
for path in sorted(glob.glob(sys.argv[1])):
    t, saved, skipped, batch = time.time(), 0, 0, []
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            batch.append(row)
            if len(batch) == 1000:
                r = save_outlets(OutletBatch(rows=batch), user=owner, db=db); saved += r['saved']; skipped += r['skipped']; batch = []
    if batch:
        r = save_outlets(OutletBatch(rows=batch), user=owner, db=db); saved += r['saved']; skipped += r['skipped']
    print(path.rsplit('/', 1)[-1], 'saved', saved, 'skipped', skipped, f'{time.time() - t:.0f}s', flush=True)
after = db.execute(text('select count(*) from market_outlets where company_id=:c'), {'c': company.id}).scalar()
print('outlets before', before, 'after', after, 'new', after - before, flush=True)
print('pincodes filled', fill_missing(db, company.id), flush=True)
db.execute(text("""update market_territories t set outlets = coalesce(s.n, 0) from market_territories t2
  left join (select tp.territory_id, count(*) n from market_outlets o join market_territory_pincodes tp
             on tp.company_id = o.company_id and tp.pincode = o.pincode where o.company_id = :c group by 1) s on s.territory_id = t2.id
  where t.id = t2.id and t.company_id = :c"""), {'c': company.id})
db.commit(); print('territory outlet counts refreshed', flush=True)
