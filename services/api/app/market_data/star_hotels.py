"""Official star classifications (Ministry of Tourism, HRACC, as listed on the NIDHI portal) matched onto market places.

A listed unit is matched to a place in the same pincode with a similar name; the match gets its star class, and its empty phone,
email and website are filled from the listing. Units with no match are added as new places (source id NIDHI-...), located at
their pincode's post offices so they fall into the right territory. Places edited by hand keep their contact details.

Units from the NIDHI *directory* (registered with the Ministry, not classified) carry no class; give them one with registered_rows(),
which sets 'Registered: <type>' (rank 0). Such a class never replaces a real classification already on a place.

Run (from services/api):  python -m app.market_data.star_hotels <file.jsonl> [<file.jsonl> ...] [--company "NexaHORECA India Demo"] [--registered]"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict

from sqlalchemy import func, select

REGISTERED = 'Registered: '
# Directory types worth adding as places: places that buy hotel supplies. Bed & breakfasts and homestays are left out.
REGISTERED_TYPES = {'Hotel', 'Resort', 'Heritage', 'Apartment Hotel', 'Guest House', 'Lodge and Tourist Home', 'Tented Accommodation', 'Farm Stay',
                    'Motel', 'Timeshare Resort', 'Camping Site', 'Hostel'}


def registered_rows(rows: list[dict], types=REGISTERED_TYPES) -> list[dict]:
    """Directory rows of the given types, with class 'Registered: <type>' so load() takes them."""
    return [{**r, 'class': (REGISTERED + r.get('type', '').strip())[:40], 'registered': True} for r in rows
            if r.get('type', '').strip() in types and not r.get('class')]


STOP = {'hotel', 'hotels', 'the', 'and', 'resort', 'resorts', 'spa', 'pvt', 'ltd', 'private', 'limited', 'inn', 'by', 'a', 'of', 'at', 'in',
        'residency', 'grand', 'suites', 'unit', 'llp', 'co', 'company', 'india'}


def rank(star_class: str) -> int:
    """5, 4, 3, 2 or 1 for star and heritage hotels (heritage grand / classic / basic count as 5 / 4 / 3); 0 for B&B, homestay and others."""
    if star_class.startswith(REGISTERED):
        return 0
    c = star_class.lower()
    m = re.search(r'([1-5])\s*-?\s*star', c)
    if m:
        return int(m.group(1))
    if 'heritage' in c:
        return 5 if 'grand' in c else 4 if 'classic' in c else 3
    return 0


def tokens(name: str) -> set[str]:
    return {w for w in re.findall(r'[a-z0-9]+', name.lower()) if w not in STOP and len(w) > 1}


def similar(a: str, b: str) -> float:
    """Share of name words in common (Jaccard). A one-word name only matches the same one word, so 'BKC' never matches 'Sofitel BKC'."""
    x, y = tokens(a), tokens(b)
    if not x or not y or (min(len(x), len(y)) == 1 and x != y):
        return 0.0
    return len(x & y) / len(x | y)


def unit_name(name: str) -> str:
    """The hotel's own name from a listed company name, e.g. 'Chalet Hotels Ltd : Unit - The Westin Powai' -> 'The Westin Powai'."""
    m = re.search(r'\(?\bunit\s*(?:of)?\s*[-:]\s*(.+?)\)?$', name, re.I)
    return m.group(1).strip() if m and len(m.group(1).strip()) > 3 else name.strip()


def phone_of(raw: str) -> str:
    digits = re.sub(r'\D', '', raw or '')
    if digits.startswith('91') and len(digits) == 12:
        digits = digits[2:]
    if len(digits) == 10 and digits[0] in '6789':
        return f'+91 {digits[:5]} {digits[5:]}'
    return raw.strip()[:40]


def website_of(raw: str) -> str:
    w = (raw or '').strip()
    if not w or '.' not in w or ' ' in w:
        return ''
    return w if w.startswith(('http://', 'https://')) else 'https://' + w


def load(db, company_id, rows: list[dict], log=print) -> dict:
    from .models import MarketOutlet as O, PostOffice as PO
    stats = defaultdict(int)
    pins = {r['pincode'] for r in rows if re.fullmatch(r'\d{6}', r.get('pincode', ''))}
    near: dict[str, list] = defaultdict(list)
    for o in db.scalars(select(O).where(O.company_id == company_id, O.pincode.in_(pins))):
        if o.kind == 'hotel':   # restaurants and bars inside a hotel never take its star class
            near[o.pincode].append(o)
    spots = {p: (lat, lon) for p, lat, lon in db.execute(
        select(PO.pincode, func.avg(PO.latitude), func.avg(PO.longitude)).where(PO.pincode.in_(pins), PO.latitude.is_not(None)).group_by(PO.pincode))}
    city_of = {p: c for p, c in db.execute(select(O.pincode, func.mode().within_group(O.city)).where(O.company_id == company_id, O.pincode.in_(pins)).group_by(O.pincode))}
    for r in rows:
        r = {**r, 'name': unit_name(r.get('name', ''))}
        star = r.get('class', '').strip()[:40]
        pin = r.get('pincode', '') if re.fullmatch(r'\d{6}', r.get('pincode', '')) else ''
        if not r.get('name') or not star:
            stats['skipped'] += 1
            continue
        best, score = None, 0.0
        for o in near.get(pin, []):
            s = similar(r['name'], o.name)
            if s > score:
                best, score = o, s
        phone, email, site = phone_of(r.get('phone', '')), (r.get('email', '') or '').strip().lower()[:200], website_of(r.get('website', ''))
        if best is not None and score >= 0.5:
            o = best
            stats['matched'] += 1
        else:
            source_id = 'NIDHI-' + hashlib.sha1(f"{r['name'].lower()}|{pin}".encode()).hexdigest()[:20]
            o = db.scalar(select(O).where(O.company_id == company_id, O.source_id == source_id))
            if o is None:
                lat, lon = spots.get(pin, (None, None))
                o = O(company_id=company_id, source_id=source_id, name=r['name'][:250], kind='hotel',
                      city=(city_of.get(pin) or r.get('city', ''))[:100], state=r.get('state', '')[:100], pincode=pin or None,
                      pincode_source='file' if pin else '', address=r.get('address', ''), latitude=lat, longitude=lon,
                      url='https://nidhi.tourism.gov.in/home/' + ('directory' if r.get('registered') else 'classified'))
                db.add(o)
                near[pin].append(o)
                stats['added'] += 1
            else:
                stats['already_added'] += 1
        if not (star.startswith(REGISTERED) and o.star_class and not o.star_class.startswith(REGISTERED)):
            o.star_class, o.star_rank = star, rank(star)
        filled = []
        if not o.manual_edit:
            if phone and not o.phone:
                o.phone = phone; filled.append('phone')
            if email and '@' in email and not o.email:
                o.email, o.email_status, o.email_checked_at = email, '', None; filled.append('email')
            if site and not o.website:
                o.website = site[:500]
        if filled and not o.contacts_from:
            o.contacts_from = ('NIDHI: ' + ' + '.join(filled))[:40]
        stats['contacts_filled'] += bool(filled)
    db.commit()
    from .tidy import refresh_territory_counts
    refresh_territory_counts(db, company_id)
    log(dict(stats))
    return dict(stats)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('files', nargs='+')
    parser.add_argument('--company', default='NexaHORECA India Demo')
    parser.add_argument('--registered', action='store_true', help='files are from the NIDHI directory: load hotel-type units as "Registered: <type>"')
    args = parser.parse_args(argv)
    from app.db.models import Company
    from app.db.session import SessionLocal
    db = SessionLocal()
    company = db.scalar(select(Company).where(Company.name == args.company))
    rows = []
    for path in args.files:
        with open(path, encoding='utf-8') as f:
            rows += [json.loads(line) for line in f if line.strip()]
    if args.registered:
        rows = registered_rows(rows)
    seen, unique = set(), []
    for r in rows:
        key = (r.get('name', '').lower(), r.get('pincode', ''))
        if key not in seen:
            seen.add(key)
            unique.append(r)
    print(len(rows), 'rows,', len(unique), 'unique')
    load(db, company.id, unique, log=print)


if __name__ == '__main__':
    main()
