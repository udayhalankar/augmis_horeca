"""Load farmer producer organisations (FPOs) that have a published contact as supplier leads (group 'Farmers (FPO)').
Sources (SFAC, Government of India):
  https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/Statewise%20list%20of%20FPOs.pdf
  https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/List%20of%20FPOs%20in%20the%20State%20of%20Maharashtra.pdf
These lists are from about 2013, so some contacts may be out of date. Nothing is sent to anyone."""
import csv, math, os, re, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fpo_people import people
import app.main  # noqa: F401
from sqlalchemy import select, func
from app.db.session import SessionLocal
from app.db.models import Company
from app.market_data.models import PostOffice, MarketTerritory
from app.supplier_finder import models as m
from app.supplier_finder.service import score

GROUP = 'Farmers (FPO)'
SOURCES = {'statewise': 'https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/Statewise%20list%20of%20FPOs.pdf',
           'maharashtra': 'https://sfacindia.com/PDFs/List-of-FPO%20identified-by-SFAC/List%20of%20FPOs%20in%20the%20State%20of%20Maharashtra.pdf'}

def key(s): return re.sub(r'[^a-z]', '', re.sub(r'\(.*?\)', '', (s or '').lower()).replace('district', ''))

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

db = SessionLocal()
company = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
pts = collections.defaultdict(list)
for d, st, lat, lon in db.execute(select(PostOffice.district, PostOffice.state, PostOffice.latitude, PostOffice.longitude).where(PostOffice.latitude.is_not(None))):
    if 6 < (lat or 0) < 37 and 68 < (lon or 0) < 98:
        pts[(key(st), key(d))].append((lat, lon))
centre = {k: (sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v)) for k, v in pts.items()}
cities = {c: (lat, lon) for c, lat, lon in db.execute(select(MarketTerritory.city, func.avg(MarketTerritory.latitude), func.avg(MarketTerritory.longitude))
                                                       .where(MarketTerritory.company_id == company.id).group_by(MarketTerritory.city)) if lat}

def locate(state, district, address):
    st = key(state)
    names = [district] + re.findall(r'Dist(?:rict)?\.?\s*[:\-]?\s*([A-Za-z ]+)', address or '')
    for n in names:
        c = centre.get((st, key(n)))
        if c: return c
    return None

existing = {(l.company_name.lower(), l.state.lower()) for l in db.scalars(select(m.Lead).where(m.Lead.company_id == company.id, m.Lead.supplies.contains([GROUP])))}
seen_reg, stats = set(), collections.Counter()
for kind, path in (('maharashtra', sys.argv[2]), ('statewise', sys.argv[1])):
    for r in csv.DictReader(open(path, encoding='utf-8')):
        reg = r['registration_no'].strip().upper()
        name = r['fpo_name'].strip()
        state = 'Odisha' if r['state'] == 'Orissa' else r['state'].strip()
        if not name or not r['phones'] or (reg and reg in seen_reg) or (name.lower(), state.lower()) in existing:
            stats['skipped'] += 1; continue
        seen_reg.add(reg); existing.add((name.lower(), state.lower()))
        c = locate(state, r['district'], r['address'])
        city, dist = '', None
        if c and cities:
            city = min(cities, key=lambda x: km(c, cities[x])); dist = round(km(c, cities[city]))
            if dist > 150: city = ''
        source = SOURCES[kind]
        found = people(r['contact'])
        phones = list(dict.fromkeys(ph for p in found for ph in p['phones'])) or r['phones'].split()
        emails = [{'email': e.lower().rstrip('.'), 'kind': 'business', 'source': source} for e in re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+', r['contact'])]
        lead = m.Lead(company_id=company.id, company_name=name[:200], website='', domain='', city=city or (r['district'] or '')[:120], state=state[:80],
                      summary=(f"Farmer producer organisation ({r['legal_form'] or 'FPO'}) in {r['district'] or state}, {state}. Major crops: {r['major_crops'] or 'not listed'}. "
                               f"Promoted under {r['programme']} with {r['resource_institution']}. Registration {reg or 'not listed'}, {r['registered']}. "
                               + (f"About {dist} km from {city}. " if city else '') + "Contact from the SFAC list (about 2013), may be out of date.")[:2000],
                      supplies=[GROUP], business_type='farmer producer org', fit=0, reasons=[], gstins=[], fssai=[], certifications=[], emails=emails,
                      phones=[{'phone': f"+91 {p[:5]} {p[5:]}", 'source': source} for p in phones],
                      sources=[{'url': source, 'note': 'SFAC list of FPOs'}], pages_checked=[], contact_persons=[{'name': (p['name'] or '(name not given)')[:120], 'designation': p['designation'], 'source': source} for p in found],
                      address=(r['address'] or '')[:500], pincode=(re.findall(r'\b[1-9]\d{5}\b', r['address'] or '') or [''])[-1], year_established='',
                      products=[{'name': p.strip(), 'category': 'Farm produce', 'specs': '', 'url': ''} for p in re.split(r'[,&/]| and ', r['major_crops'] or '') if p.strip()][:20],
                      status='new', note='')
        lead.score, lead.reasons = score(lead)
        db.add(lead); stats['added'] += 1; stats['near_city' if city else 'far'] += 1
db.commit()
print(dict(stats))
