"""Summary of supplier leads: how many have email, phone, products, people, address."""
import collections
from sqlalchemy import select
from app.db.session import SessionLocal
import app.main  # noqa: F401  (loads every model)
from app.supplier_finder import models as m

db = SessionLocal()
rows = db.scalars(select(m.Lead).order_by(m.Lead.created_at.desc())).all()
c = collections.Counter()
groups = collections.Counter()
for r in rows:
    c['n'] += 1
    c['email'] += bool(r.emails); c['phone'] += bool(r.phones); c['products'] += bool(r.products)
    c['person'] += bool(r.contact_persons); c['address'] += bool(r.address)
    for g in r.supplies or []:
        groups[g if isinstance(g, str) else str(g)] += 1
print(dict(c))
print(groups.most_common(15))
for r in rows[:15]:
    print(r.company_name, '|', r.domain, '|', [x.get('email') for x in r.emails or []][:2], '|',
          [x.get('phone') for x in r.phones or []][:2], '|', [x.get('name') for x in r.contact_persons or []][:2], '|',
          [x.get('name') for x in r.products or []][:4])
