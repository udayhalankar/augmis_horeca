"""Rewrite contact people and phones of FPO leads from the SFAC source text, using fpo_people.people()."""
import csv, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app.main  # noqa: F401
from sqlalchemy import select
from app.db.session import SessionLocal
from app.supplier_finder import models as m
from fpo_people import people

SOURCES = {'statewise': 'https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/Statewise%20list%20of%20FPOs.pdf',
           'maharashtra': 'https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/List%20of%20FPOs%20in%20the%20State%20of%20Maharashtra.pdf'}
raw = {}
for kind, path in (('statewise', sys.argv[1]), ('maharashtra', sys.argv[2])):
    for r in csv.DictReader(open(path, encoding='utf-8')):
        state = 'Odisha' if r['state'] == 'Orissa' else r['state'].strip()
        raw[(r['fpo_name'].strip().lower(), state.lower())] = (r['contact'], SOURCES[kind])
db = SessionLocal()
n = 0
for lead in db.scalars(select(m.Lead).where(m.Lead.supplies.contains(['Farmers (FPO)']))):
    hit = raw.get((lead.company_name.lower(), lead.state.lower()))
    if not hit: continue
    found = people(hit[0])
    lead.contact_persons = [{'name': p['name'] or '(name not given)', 'designation': p['designation'], 'source': hit[1]} for p in found]
    phones = []
    for p in found:
        for ph in p['phones']:
            if ph not in phones: phones.append(ph)
    if phones: lead.phones = [{'phone': f'+91 {x[:5]} {x[5:]}', 'source': hit[1]} for x in phones]
    n += 1
db.commit()
print('rewritten', n)
