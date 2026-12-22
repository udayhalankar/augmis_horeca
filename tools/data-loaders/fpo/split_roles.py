"""Split the role (Chairman, Director, CEO ...) out of FPO contact names loaded from the SFAC lists."""
import re
import app.main  # noqa: F401
from sqlalchemy import select
from app.db.session import SessionLocal
from app.supplier_finder import models as m

ROLE = re.compile(r'\s+((?:Managing |Executive |Board )?(?:Director|Chairman|Chairperson|Chair Person|President|Vice President|Secretary|Treasurer|CEO|Chief Executive Officer|'
                  r'Promoter|Member|Coordinator|Co-ordinator|Manager|Accountant|Founder|Proprietor)(?:\s*(?:&|and|/)\s*\w+)*)\b.*$', re.I)
db = SessionLocal()
n = 0
for lead in db.scalars(select(m.Lead).where(m.Lead.supplies.contains(['Farmers (FPO)']))):
    people = []
    for p in lead.contact_persons or []:
        name, role = p.get('name', ''), p.get('designation', '')
        mm = ROLE.search(name)
        if mm and not role:
            name, role = name[:mm.start()].strip(' ,-'), mm.group(1).strip()
        name = re.sub(r'^(Shri|Smt|Sri|Mr|Mrs|Ms|Dr)\.?\s*', '', name).strip(' ,.-')
        people.append({**p, 'name': name, 'designation': role})
    if people != lead.contact_persons:
        lead.contact_persons = people; n += 1
db.commit()
print('updated', n)
