"""Add the nearest territory city and its distance to each FPO in the SFAC list, using post-office coordinates for the FPO's district.
Source: SFAC, State-wise list of registered FPOs under the Central Sector Scheme for 10,000 FPOs, as on 24-02-2025 (no phone or e-mail in the source)."""
import csv, math, re, sys, collections
import app.main  # noqa: F401
from sqlalchemy import select, func
from app.db.session import SessionLocal
from app.market_data.models import PostOffice, MarketTerritory

def key(s): return re.sub(r'[^a-z]', '', re.sub(r'\(.*?\)', '', s.lower()).replace('district', ''))

db = SessionLocal()
dist = collections.defaultdict(list)
for d, st, lat, lon in db.execute(select(PostOffice.district, PostOffice.state, PostOffice.latitude, PostOffice.longitude).where(PostOffice.latitude.is_not(None))):
    if 6 < (lat or 0) < 37 and 68 < (lon or 0) < 98:
        dist[(key(st), key(d))].append((lat, lon))
centre = {k: (sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v)) for k, v in dist.items()}
by_district = collections.defaultdict(list)
for (st, d), c in centre.items(): by_district[d].append((st, c))
cities = {}
for city, grade, lat, lon in db.execute(select(MarketTerritory.city, func.min(MarketTerritory.grade), func.avg(MarketTerritory.latitude), func.avg(MarketTerritory.longitude)).group_by(MarketTerritory.city)):
    if lat: cities[city] = (grade, lat, lon)

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

src, dst = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(src, encoding='utf-8')))
found = 0
for r in rows:
    d, st = key(r['district']), key(r['state'])
    c = centre.get((st, d))
    if c is None:
        options = by_district.get(d) or [(s, cc) for (s, dd), cc in centre.items() if s == st and (dd.startswith(d[:6]) or d.startswith(dd[:6]))]
        c = options[0][1] if options else None
    r['nearest_city'] = r['city_grade'] = r['km_to_city'] = ''
    if c:
        found += 1
        city = min(cities, key=lambda x: km(c, cities[x][1:]))
        r['nearest_city'], r['city_grade'], r['km_to_city'] = city, cities[city][0], round(km(c, cities[city][1:]))
w = csv.DictWriter(open(dst, 'w', newline='', encoding='utf-8'), fieldnames=list(rows[0].keys()))
w.writeheader(); w.writerows(sorted(rows, key=lambda r: (r['km_to_city'] == '', r['km_to_city'] if r['km_to_city'] != '' else 0)))
near = [r for r in rows if r['km_to_city'] != '' and r['km_to_city'] <= 150]
print('fpos', len(rows), 'located', found, 'within 150 km of a territory city', len(near))
print(collections.Counter(r['nearest_city'] for r in near).most_common(15))
