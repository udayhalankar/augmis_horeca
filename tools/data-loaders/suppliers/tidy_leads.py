"""Re-apply site_profile's name and product filters to supplier leads saved earlier."""
from sqlalchemy import select
from app.db.session import SessionLocal
import app.main  # noqa: F401  (loads every model)
from app.supplier_finder import models as m
from app.supplier_finder.site_profile import tidy

db = SessionLocal()
changed = 0
for lead in db.scalars(select(m.Lead).where(m.Lead.business_type != 'farmer producer org')):
    # FPO contacts come from government lists where a single first name is normal; leave them alone.
    if '<' in lead.company_name or '-->' in lead.company_name:
        lead.company_name = lead.domain
        changed += 1
    people, products = tidy(lead.contact_persons, lead.products)
    if people != (lead.contact_persons or []) or products != (lead.products or []):
        lead.contact_persons, lead.products = people, products
        changed += 1
db.commit()
print('tidied', changed)
