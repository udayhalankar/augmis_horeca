"""Re-read each web-found supplier's site and add back products the filters now accept. Only adds; never removes or reorders.
Run from services/api:  PYTHONPATH=. .venv/Scripts/python.exe ../../artifacts/suppliers/restore_products.py"""
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from sqlalchemy import select
import app.main  # noqa: F401  (loads every model)
from app.db.session import SessionLocal
from app.supplier_finder import models as m, site_profile

warnings.filterwarnings('ignore')
db = SessionLocal()
leads = list(db.scalars(select(m.Lead).where(m.Lead.business_type != 'farmer producer org', m.Lead.website != '')))
print(len(leads), 'sites', flush=True)
added = leads_changed = failed = 0
with ThreadPoolExecutor(max_workers=8) as pool:
    futures = {pool.submit(site_profile.read, l.website): l for l in leads}
    for n, f in enumerate(as_completed(futures), 1):
        l = futures[f]
        try:
            r = f.result()
        except Exception:
            failed += 1
            continue
        if r.get('status') != 'read':
            failed += 1
            continue
        have = {p['name'].lower() for p in l.products or []}
        new = [p for p in r.get('products', []) if p['name'].lower() not in have and site_profile.good_product(p['name'])]
        if new:
            l.products = [*(l.products or []), *new]
            added += len(new); leads_changed += 1
            db.commit()
        if n % 25 == 0:
            print(n, 'read;', leads_changed, 'leads got', added, 'products back;', failed, 'unreadable', flush=True)
print('done:', leads_changed, 'leads got', added, 'products back;', failed, 'unreadable', flush=True)
