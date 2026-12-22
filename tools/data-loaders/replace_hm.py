"""Archive the demo company's HM- draft products and load with the regenerated item master. Refuses if any HM- product is no longer a draft."""
import csv
from pathlib import Path
from sqlalchemy import select, func
from app.db.session import SessionLocal
from app.db.models import Company
from app.masters import models as master
db = SessionLocal()
c = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
P, F = master.Product, master.ProductFamily
other = db.scalar(select(func.count()).select_from(P).where(P.company_id == c.id, P.code.like('HM-%'), P.catalogue_status != 'draft'))
assert other == 0, f'{other} HM- products are no longer drafts; not touching them'
# Business records cannot be deleted, so the old drafts are archived: inactive, with codes freed for the new import.
stamp = 'ARCH1-'
n = f = 0
for model in (P, F):
    for row in db.scalars(select(model).where(model.company_id == c.id, model.code.like('HM-%'))):
        row.code = stamp + row.code; row.is_active = False; row.version += 1
        if model is P: n += 1
        else: f += 1
cats = {x.code: x for x in db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == c.id))}
renamed = 0
for r in csv.DictReader(open(Path('../../docs/item-master/product-categories.csv'), encoding='utf-8')):
    if r['code'] in cats and cats[r['code']].name != r['name']:
        cats[r['code']].name = r['name']; renamed += 1
db.commit()
print('archived products', n, 'families', f, 'renamed categories', renamed)
