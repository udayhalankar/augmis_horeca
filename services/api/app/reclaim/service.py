"""RECLAIM setup rules shared by the staff screens and the portal."""
import gzip
import re
import uuid
from pathlib import Path
from math import asin, cos, radians, sin, sqrt
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from app.db.models import utcnow
from app.sales import common as c
from . import models as m

CATEGORIES = {'business': 'Vyapar Sahayata (Business Errands)', 'temple': 'Mandir Seva (Temple Services)', 'ancestral': 'Pitru Seva (Ancestral Rites)',
              'shanti': 'Shanti Seva (Dosh and Shanti Poojas)', 'home': 'Griha Seva (Home Ceremonies)', 'family': 'Family care', 'other': 'Other services'}
MODELS = {'commission': 'SevaSutra commission; paid through SevaSutra', 'subscription': 'Provider subscription; paid through SevaSutra without commission'}
RITUAL_RULES = ['Only priests whose training SevaSutra has checked.', 'Photos or video only where the temple allows it, and only with consent.',
                'No promised results, astrology claims or fear-based advice.', 'Temple fees and offerings are shown separately from the service fee.']
# (code, name, description, safety rules, category, pricing model). The two business services are offered from the start;
# the others are suggestions that staff switch on when they are ready.
SERVICES = [
    ('payment-follow-up', 'Business payment follow-up', 'Contact a business about overdue, undisputed invoices, reconcile the account and record commitments to pay.',
     ['Never collect or receive the overdue money; the debtor pays the requester directly.',
      'No threats, harassment, home visits or contact with family, neighbours or other third parties.',
      'Only undisputed invoices between businesses.'], 'business', 'commission'),
    ('errands-inspections', 'Business errands and inspections', 'Pick up and drop business documents, or inspect a site or property and send a photo report.',
     ['No cash, valuables, hazardous goods, people or animals.', 'No entry without permission from the owner or occupier.', 'No legal, medical or emergency services.'],
     'business', 'commission'),
]
SUGGESTED = [
    ('temple-abhishek', 'Abhishek and pooja at a temple', 'A priest performs abhishek or pooja at the temple you choose, in your family\'s name, with a photo or video where allowed.', 'temple'),
    ('rudrabhishek', 'Rudrabhishek', 'Rudrabhishek performed for you at a Shiva temple of your choice.', 'temple'),
    ('satyanarayan-pooja', 'Satyanarayan pooja', 'Satyanarayan pooja at a temple or at your home.', 'temple'),
    ('archana-sankalp', 'Archana or sankalp in your name', 'An archana or sankalp offered in your family\'s names and gotra.', 'temple'),
    ('annadaan', 'Annadaan and offerings', 'Food donation or offerings at a temple, in your name, with a receipt.', 'temple'),
    ('prasad-delivery', 'Prasad delivered home', 'Prasad collected from the temple and delivered to your address, packed hygienically.', 'temple'),
    ('shraddh', 'Shraddh', 'Shraddh rites for your ancestors performed by a qualified priest.', 'ancestral'),
    ('tarpan-pind-daan', 'Tarpan and Pind daan', 'Tarpan and Pind daan at a holy place such as Trimbakeshwar or Ramkund.', 'ancestral'),
    ('narayan-nagbali', 'Narayan Nagbali and Tripindi Shraddh', 'Narayan Nagbali or Tripindi Shraddh at Trimbakeshwar, with the required arrangements.', 'ancestral'),
    ('asthi-visarjan', 'Asthi visarjan', 'Immersion of ashes at Ramkund or another holy river, with the rites, done respectfully.', 'ancestral'),
    ('punyatithi', 'Death anniversary rites', 'Yearly rites on a loved one\'s death anniversary.', 'ancestral'),
    ('kaal-sarp-pooja', 'Kaal Sarp dosh pooja', 'Kaal Sarp dosh pooja at Trimbakeshwar or another temple of your choice.', 'shanti'),
    ('navagraha-shanti', 'Navagraha shanti', 'Navagraha shanti pooja performed for you.', 'shanti'),
    ('mahamrityunjay-jaap', 'Mahamrityunjay jaap', 'Mahamrityunjay jaap by qualified priests.', 'shanti'),
    ('griha-pravesh', 'Griha pravesh and Vastu shanti', 'Griha pravesh or Vastu shanti at your new home.', 'home'),
    ('havan', 'Havan', 'A havan at your home or another place you choose.', 'home'),
    ('family-ceremony', 'Family ceremonies', 'A priest for naming, Ganesh sthapana or other family ceremonies.', 'home'),
    ('elder-visit', 'Visit an elderly parent', 'A visit to an elderly parent or relative, with a short photo report.',
     ['Visits only with the elder\'s agreement.', 'No medical advice or treatment.', 'No handling of cash, cards or valuables.'], 'family'),
    ('elder-escort', 'Accompany an elder', 'Accompany an elder to a hospital, bank or government office.',
     ['Only with the elder\'s agreement.', 'No signing documents or deciding for the elder.', 'No handling of cash, cards or valuables.'], 'family'),
    ('property-check', 'Home and property check', 'Check on a house or flat and send a photo report.',
     ['Only with the owner\'s permission and keys handed over properly.', 'No repairs or payments on the owner\'s behalf unless agreed in writing.'], 'family'),
]


def catalogue():
    """Every built-in service as (code, name, description, rules, category, model, offered from the start)."""
    out = [(*row, True) for row in SERVICES]
    for row in SUGGESTED:
        code, name, description, *rest = row
        rules, category = (rest[0], rest[1]) if len(rest) == 2 else (RITUAL_RULES, rest[0])
        out.append((code, name, description, rules, category, 'commission' if category == 'business' else 'subscription', False))
    return out


# Official names, with the older spellings people still use.
CITIES = [
    ('Mumbai', 'Maharashtra', ['Bombay'], '19.07600', '72.87770'), ('Pune', 'Maharashtra', ['Poona'], '18.52040', '73.85670'),
    ('Bengaluru', 'Karnataka', ['Bangalore'], '12.97160', '77.59460'), ('Hyderabad', 'Telangana', [], '17.38500', '78.48670'),
    ('Nashik', 'Maharashtra', ['Nasik'], '19.99750', '73.78980'), ('Nagpur', 'Maharashtra', [], '21.14580', '79.08820'),
    ('Satara', 'Maharashtra', [], '17.68050', '74.01830'), ('Kolhapur', 'Maharashtra', [], '16.70500', '74.24330'),
    ('Ahilyanagar', 'Maharashtra', ['Ahmednagar'], '19.09480', '74.74800'), ('Chhatrapati Sambhajinagar', 'Maharashtra', ['Aurangabad'], '19.87620', '75.34330'),
]

KINDS = {'city': 'City', 'town': 'Town', 'area': 'Area or village', 'temple': 'Temple or place of worship'}
TOWNS = ('city', 'town')   # kinds that other places sit under
# A starting list of towns and of areas, villages and temples within them, added once to every company (staff add the rest, and
# providers suggest places). (name, kind, district, state, the town or city it is in, other spellings, latitude, longitude).
# Positions are approximate: staff should check them on a map; they only decide which places count as nearby.
PLACES = [
    ('Thane', 'city', 'Thane', 'Maharashtra', '', [], '19.21830', '72.97810'), ('Navi Mumbai', 'city', 'Thane', 'Maharashtra', '', [], '19.03300', '73.02970'),
    ('Solapur', 'city', 'Solapur', 'Maharashtra', '', ['Sholapur'], '17.65990', '75.90640'), ('Sangli', 'city', 'Sangli', 'Maharashtra', '', [], '16.85240', '74.58150'),
    ('Ratnagiri', 'city', 'Ratnagiri', 'Maharashtra', '', [], '16.99020', '73.31200'), ('Nanded', 'city', 'Nanded', 'Maharashtra', '', [], '19.13830', '77.32100'),
    ('Latur', 'city', 'Latur', 'Maharashtra', '', [], '18.40880', '76.56040'), ('Jalgaon', 'city', 'Jalgaon', 'Maharashtra', '', [], '21.00770', '75.56260'),
    ('Amravati', 'city', 'Amravati', 'Maharashtra', '', [], '20.93740', '77.77960'), ('Akola', 'city', 'Akola', 'Maharashtra', '', [], '20.70020', '77.00820'),
    ('Vengurla', 'town', 'Sindhudurg', 'Maharashtra', '', ['Vengurle'], '15.86140', '73.63400'), ('Malvan', 'town', 'Sindhudurg', 'Maharashtra', '', [], '16.05980', '73.46900'),
    ('Sawantwadi', 'town', 'Sindhudurg', 'Maharashtra', '', [], '15.90500', '73.82100'), ('Kudal', 'town', 'Sindhudurg', 'Maharashtra', '', [], '16.01100', '73.68700'),
    ('Kankavli', 'town', 'Sindhudurg', 'Maharashtra', '', [], '16.26500', '73.71000'), ('Devgad', 'town', 'Sindhudurg', 'Maharashtra', '', ['Devgarh'], '16.38000', '73.39000'),
    ('Chiplun', 'town', 'Ratnagiri', 'Maharashtra', '', [], '17.53000', '73.51500'), ('Dapoli', 'town', 'Ratnagiri', 'Maharashtra', '', [], '17.75900', '73.18600'),
    ('Guhagar', 'town', 'Ratnagiri', 'Maharashtra', '', [], '17.48400', '73.19300'), ('Rajapur', 'town', 'Ratnagiri', 'Maharashtra', '', [], '16.65400', '73.51700'),
    ('Alibag', 'town', 'Raigad', 'Maharashtra', '', ['Alibaug'], '18.64140', '72.87220'), ('Panvel', 'town', 'Raigad', 'Maharashtra', '', [], '18.98940', '73.11750'),
    ('Pandharpur', 'town', 'Solapur', 'Maharashtra', '', [], '17.67800', '75.33100'), ('Tuljapur', 'town', 'Dharashiv', 'Maharashtra', '', [], '18.01100', '76.07000'),
    ('Shirdi', 'town', 'Ahilyanagar', 'Maharashtra', '', [], '19.76600', '74.47700'), ('Jejuri', 'town', 'Pune', 'Maharashtra', '', [], '18.27600', '74.16100'),
    ('Alandi', 'town', 'Pune', 'Maharashtra', '', [], '18.67700', '73.89700'), ('Ambajogai', 'town', 'Beed', 'Maharashtra', '', [], '18.73300', '76.38400'),
    ('Parli Vaijnath', 'town', 'Beed', 'Maharashtra', '', ['Parli'], '18.85100', '76.53500'), ('Mahur', 'town', 'Nanded', 'Maharashtra', '', ['Mahurgad'], '19.82700', '77.92200'),
    ('Aravali', 'area', 'Sindhudurg', 'Maharashtra', 'Vengurla', ['Aravli', 'Sateri temple'], '15.81700', '73.65300'),
    ('Redi', 'area', 'Sindhudurg', 'Maharashtra', 'Vengurla', ['Redi Ganpati'], '15.74400', '73.66900'),
    ('Shiroda', 'area', 'Sindhudurg', 'Maharashtra', 'Vengurla', [], '15.77400', '73.66400'),
    ('Tarkarli', 'area', 'Sindhudurg', 'Maharashtra', 'Malvan', [], '16.03300', '73.47900'),
    ('Kunkeshwar', 'area', 'Sindhudurg', 'Maharashtra', 'Devgad', ['Kunkeshwar temple'], '16.33300', '73.39200'),
    ('Ganpatipule', 'area', 'Ratnagiri', 'Maharashtra', 'Ratnagiri', ['Ganapatipule'], '17.14500', '73.26600'),
    ('Trimbakeshwar', 'area', 'Nashik', 'Maharashtra', 'Nashik', ['Trimbak'], '19.93200', '73.53000'),
    ('Shani Shingnapur', 'area', 'Ahilyanagar', 'Maharashtra', 'Ahilyanagar', ['Shingnapur'], '19.35300', '74.85700'),
    ('Bhimashankar', 'area', 'Pune', 'Maharashtra', 'Pune', [], '19.07200', '73.53600'), ('Dehu', 'area', 'Pune', 'Maharashtra', 'Pune', [], '18.71800', '73.76700'),
    ('Morgaon', 'area', 'Pune', 'Maharashtra', 'Pune', ['Mayureshwar'], '18.27900', '74.32200'), ('Theur', 'area', 'Pune', 'Maharashtra', 'Pune', ['Chintamani'], '18.51900', '74.04900'),
    ('Ranjangaon', 'area', 'Pune', 'Maharashtra', 'Pune', ['Mahaganapati'], '18.75600', '74.23900'), ('Lenyadri', 'area', 'Pune', 'Maharashtra', 'Pune', ['Girijatmaj'], '19.24000', '73.88500'),
    ('Ozar', 'area', 'Pune', 'Maharashtra', 'Pune', ['Vighneshwar'], '19.18900', '73.95400'),
    ('Siddhatek', 'area', 'Ahilyanagar', 'Maharashtra', 'Ahilyanagar', ['Siddhivinayak Siddhatek'], '18.44500', '74.72700'),
    ('Pali', 'area', 'Raigad', 'Maharashtra', 'Alibag', ['Ballaleshwar'], '18.54200', '73.21900'),
    ('Jyotiba', 'area', 'Kolhapur', 'Maharashtra', 'Kolhapur', ['Wadi Ratnagiri', 'Jotiba'], '16.79200', '74.17900'),
    ('Narsobawadi', 'area', 'Kolhapur', 'Maharashtra', 'Kolhapur', ['Nrusinhwadi', 'Narsinhwadi'], '16.69200', '74.59800'),
    ('Verul', 'area', 'Chhatrapati Sambhajinagar', 'Maharashtra', 'Chhatrapati Sambhajinagar', ['Ellora', 'Grishneshwar'], '20.02500', '75.17000'),
    ('Aundha Nagnath', 'area', 'Hingoli', 'Maharashtra', '', ['Aundha'], '19.54000', '77.04500'),
]


PLACES_VERSION = 1    # bump when PLACES or data/india_places.tsv.gz change, so every company picks up the new places once
INDIA_PLACES = Path(__file__).parent / 'data' / 'india_places.tsv.gz'   # GeoNames (CC BY 4.0): Indian cities and towns of 500 people or more
MATCH_KM = 15         # a GeoNames place this close to a listed place of the same name is the same place


def ensure_setup(db, company_id):
    """Create the pilot defaults the first time a company opens RECLAIM. Safe to repeat; never changes saved values."""
    created = db.execute(insert(m.Settings).values(company_id=company_id, is_open=False, commission_percent=10, review_days=7, reminder_days=[3, 6],
        provider_response_hours=24, auto_approve=True, version=1, updated_at=utcnow()).on_conflict_do_nothing().returning(m.Settings.company_id)).scalar_one_or_none()
    if created:
        add_missing_services(db, company_id)
        for name, state, aliases, lat, lng in CITIES:
            db.add(m.City(company_id=company_id, name=name, state=state, aliases=aliases, latitude=lat, longitude=lng))
        db.commit()
    add_missing_services(db, company_id)
    settings = db.get(m.Settings, company_id)
    if settings.places_version < PLACES_VERSION:
        settings = db.scalar(select(m.Settings).where(m.Settings.company_id == company_id).with_for_update().execution_options(populate_existing=True))
        if settings.places_version < PLACES_VERSION:   # another request may have done it while this one waited
            add_missing_places(db, company_id); import_india_places(db, company_id)
            settings.places_version = PLACES_VERSION
        db.commit()
    return settings


def india_places():
    """Rows of the built-in list: (geonames id, name, kind, district, state, latitude, longitude, aliases, population)."""
    with gzip.open(INDIA_PLACES, 'rt', encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'): continue
            gid, name, kind, district, state, lat, lng, aliases, pop = line.rstrip('\n').split('\t')
            yield int(gid), name, kind, district, state, lat, lng, [a for a in aliases.split(';') if a], int(pop or 0)


def import_india_places(db, company_id):
    """Add every Indian city and town from the built-in list. A listed place with the same name (or other spelling) in the same state,
    within MATCH_KM, is the same place: it keeps its name and only gains the GeoNames link (and a district if it had none).
    Never changes or removes a saved place; a name already used in the same district is skipped."""
    rows = list(db.scalars(select(m.City).where(m.City.company_id == company_id)))
    linked = {x.geonames_id for x in rows if x.geonames_id}
    by_name: dict = {}
    for x in rows:
        for n in (x.name, *(x.aliases or [])): by_name.setdefault((n.lower(), x.state.lower()), []).append(x)
    used = {(x.name.lower(), x.district.lower(), x.state.lower()) for x in rows}
    new = []
    for gid, name, kind, district, state, lat, lng, aliases, pop in sorted(india_places(), key=lambda r: -r[8]):   # bigger places first
        if gid in linked: continue
        point = _Point(lat, lng)
        same = next((x for n in (name, *aliases) for x in by_name.get((n.lower(), state.lower()), [])
                     if x.kind in TOWNS and not x.geonames_id and distance_km(x, point) <= MATCH_KM), None)
        if same:
            same.geonames_id = gid; linked.add(gid)
            if not same.district: same.district = district
            continue
        key = (name.lower(), district.lower(), state.lower())
        if key in used: continue
        used.add(key); linked.add(gid)
        new.append({'id': uuid.uuid4(), 'company_id': company_id, 'name': name, 'kind': kind, 'district': district, 'state': state, 'aliases': aliases,
                    'latitude': lat, 'longitude': lng, 'geonames_id': gid, 'is_active': True, 'version': 1, 'proposal': '', 'proposal_note': '', 'map_ref': ''})
    db.flush()
    for i in range(0, len(new), 1000): db.execute(insert(m.City), new[i:i + 1000])


class _Point:
    def __init__(self, lat, lng): self.latitude, self.longitude = lat, lng


def add_missing_places(db, company_id):
    """Add places from PLACES this company does not have yet (matched by name and state). Never changes a saved place."""
    rows = list(db.scalars(select(m.City).where(m.City.company_id == company_id)))
    known = {(x.name.lower(), x.state.lower()): x for x in rows}
    if all((name.lower(), state.lower()) in known for name, _, _, state, *_ in PLACES): return
    for name, kind, district, state, parent, aliases, lat, lng in PLACES:
        if (name.lower(), state.lower()) in known: continue
        up = known.get((parent.lower(), state.lower())) if parent else None
        row = m.City(company_id=company_id, name=name, kind=kind, district=district, state=state, parent_id=up.id if up else None, aliases=aliases, latitude=lat, longitude=lng)
        db.add(row); db.flush(); known[(name.lower(), state.lower())] = row
    db.commit()


def add_missing_services(db, company_id):
    """Add built-in services this company does not have yet (new suggestions arrive switched off). Never changes a saved service."""
    known = set(db.scalars(select(m.Service.code).where(m.Service.company_id == company_id)))
    added = False
    for code, name, description, rules, category, model, offered in catalogue():
        if code not in known:
            db.add(m.Service(company_id=company_id, code=code, name=name, description=description, rules=rules, category=category, model=model, is_active=offered)); added = True
    if added: db.commit()


def distance_km(a, b):
    """Straight-line distance between two city centres."""
    lat1, lng1, lat2, lng2 = (radians(float(x)) for x in (a.latitude, a.longitude, b.latitude, b.longitude))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def nearest(city, cities):
    """Other active cities, closest first: the order in which an unanswered case is offered onward."""
    return sorted(((o, round(distance_km(city, o))) for o in cities if o.id != city.id and o.is_active), key=lambda p: (p[1], p[0].name))


def settings_out(s): return {k: getattr(s, k) for k in ('is_open', 'commission_percent', 'review_days', 'reminder_days', 'provider_response_hours', 'auto_approve', 'subscription_fee', 'version')}
def branded(text):
    """Service text as people see it: the app is called SevaSutra (texts saved before the name changed still say RECLAIM)."""
    if isinstance(text, list): return [branded(x) for x in text]
    return re.sub(r'\bRECLAIM\b', 'SevaSutra', text) if isinstance(text, str) else text


def service_text(s, keys):
    return {k: branded(getattr(s, k)) if k in ('name', 'description', 'rules') else getattr(s, k) for k in keys}


def service_out(s): return service_text(s, ('id', 'code', 'name', 'description', 'rules', 'category', 'model', 'is_active', 'proposal', 'proposal_note', 'version'))


def city_out(city, names=None):
    """names: {id: name} of the company's places, for the parent town's name."""
    return {**{k: getattr(city, k) for k in ('id', 'name', 'state', 'district', 'kind', 'parent_id', 'aliases', 'latitude', 'longitude', 'is_active', 'proposal', 'proposal_note', 'map_ref', 'geonames_id', 'temple_id', 'pincode', 'version')},
            'parent': (names or {}).get(city.parent_id, '') if city.parent_id else ''}


def places_out(db, company_id):
    """Every listed place in a compact form for the pickers (several thousand): states once, then
    [id, name, kind, district, state index, parent town, other spellings, parent town's id] per place."""
    rows = db.execute(select(m.City.id, m.City.name, m.City.kind, m.City.district, m.City.state, m.City.parent_id, m.City.aliases)
                      .where(m.City.company_id == company_id, m.City.is_active).order_by(m.City.state, m.City.district, m.City.name)).all()
    names = {r.id: r.name for r in rows}
    states = sorted({r.state for r in rows}); index = {x: i for i, x in enumerate(states)}
    return {'states': states, 'places': [[str(r.id), r.name, r.kind, r.district, index[r.state], names.get(r.parent_id, '') if r.parent_id else '', r.aliases or [], str(r.parent_id or '')] for r in rows],
            'source': 'Includes place data from GeoNames (geonames.org), CC BY 4.0.'}


AREA_PARENT_KM = 40   # an added area belongs to the nearest listed city or town of its state this close


def search_localities(db, company_id, q, limit=20):
    """Areas from the post office list matching a name (start of the name first) or a PIN, leaving out those already listed."""
    q = q.strip()
    if q.isdigit(): rows = list(db.scalars(select(m.Locality).where(m.Locality.pincode.startswith(q)).order_by(m.Locality.pincode, m.Locality.name).limit(limit * 3)))
    else:
        low = q.lower()
        rows = list(db.scalars(select(m.Locality).where(func.lower(m.Locality.name).startswith(low, autoescape=True)).order_by(func.length(m.Locality.name), m.Locality.name).limit(limit * 3)))
        if len(rows) < limit and len(low) >= 4:
            rows += [x for x in db.scalars(select(m.Locality).where(func.lower(m.Locality.name).contains(low, autoescape=True)).order_by(m.Locality.name).limit(limit * 3)) if x not in rows]
    if not rows: return []
    listed = {(x.name.lower(), x.state.lower(), x.district.lower()) for x in db.scalars(select(m.City).where(
        m.City.company_id == company_id, m.City.is_active, func.lower(m.City.name).in_({x.name.lower() for x in rows})))}
    out = [x for x in rows if (x.name.lower(), x.state.lower(), x.district.lower()) not in listed and (x.name.lower(), x.state.lower(), '') not in listed]
    return [{'type': 'area', 'id': x.id, 'name': x.name, 'pincode': x.pincode, 'district': x.district, 'state': x.state} for x in out[:limit]]


def search_temples(db, company_id, q, limit=12):
    """Temples and other places of worship whose name or other names contain every word typed (a word may also match the town,
    district or state: "hanuman pune"), best known first, leaving out those already listed."""
    terms = [t for t in q.lower().replace(',', ' ').split() if t]
    if len(q.strip()) < 3 or q.strip().isdigit(): return []
    hay = func.lower(m.Temple.find + ' ' + m.Temple.grp + ' ' + m.Temple.near + ' ' + m.Temple.district + ' ' + m.Temple.state)
    first = func.lower(m.Temple.name).startswith(terms[0], autoescape=True)
    rows = list(db.scalars(select(m.Temple).where(*(hay.contains(t, autoescape=True) for t in terms))
                           .order_by(m.Temple.fame.desc(), first.desc(), func.length(m.Temple.name), m.Temple.name).limit(limit * 2)))
    listed = set(db.scalars(select(m.City.temple_id).where(m.City.company_id == company_id, m.City.temple_id.in_([r.id for r in rows])))) if rows else set()
    return [{'type': 'temple', 'id': r.id, 'name': r.name, 'near': r.near, 'district': r.district, 'state': r.state, 'group': r.grp, 'religion': r.religion}
            for r in rows if r.id not in listed][:limit]


def search_places(db, company_id, q):
    """What the place sheets fetch as people type: temples, then post office areas."""
    return search_temples(db, company_id, q) + search_localities(db, company_id, q)


def adopt_temple(db, company_id, temple_id):
    """The company's place for a temple from the shared list: the one already added, or a new place of kind temple under the
    nearest listed city or town (within 40 km), named "Name (town)" if the name is taken in that district."""
    t = db.get(m.Temple, temple_id)
    if not t: return None
    have = db.scalar(select(m.City).where(m.City.company_id == company_id, m.City.temple_id == t.id))
    if have: return have
    from .cases import km_from   # SQL distance
    d = km_from(t.latitude, t.longitude)
    parent = db.execute(select(m.City, d).where(m.City.company_id == company_id, m.City.is_active, m.City.kind.in_(TOWNS), func.lower(m.City.state) == t.state.lower())
                        .order_by(d).limit(1)).first()
    def taken(n): return db.scalar(select(m.City.id).where(m.City.company_id == company_id, func.lower(m.City.name) == n.lower(),
                                                          func.lower(m.City.district) == t.district.lower(), func.lower(m.City.state) == t.state.lower()))
    name = t.name[:120]
    for other in (f'{t.name} ({t.near})', f'{t.name} ({t.near}, {t.id})'):
        if not taken(name): break
        name = other[:120]
    row = m.City(company_id=company_id, name=name, kind='temple', district=t.district, state=t.state, temple_id=t.id,
                 aliases=[a for a in t.aliases.split(';') if a][:8], parent_id=parent[0].id if parent and parent[1] <= AREA_PARENT_KM else None,
                 latitude=t.latitude, longitude=t.longitude, is_active=True, version=1)
    db.add(row); db.flush()
    return row


def adopt_place(db, company_id, locality_id=None, temple_id=None):
    """A post office area or a temple chosen in a place sheet, as one of the company's places."""
    return adopt_temple(db, company_id, temple_id) if temple_id else adopt_locality(db, company_id, locality_id)


def adopt_locality(db, company_id, locality_id):
    """The company's place for an area from the post office list: the one already listed under that name in that district, or a new area
    under the nearest listed city or town."""
    loc = db.get(m.Locality, locality_id)
    if not loc: return None
    same = db.scalars(select(m.City).where(m.City.company_id == company_id, func.lower(m.City.name) == loc.name.lower(), func.lower(m.City.state) == loc.state.lower(),
                                           func.lower(m.City.district).in_((loc.district.lower(), ''))))
    for x in same:
        if not x.pincode or x.pincode == loc.pincode: return x
    name = loc.name if not db.scalar(select(m.City.id).where(m.City.company_id == company_id, func.lower(m.City.name) == loc.name.lower(),
                                                              func.lower(m.City.district) == loc.district.lower(), func.lower(m.City.state) == loc.state.lower())) else f'{loc.name} ({loc.pincode})'
    from .cases import km_from   # SQL distance
    d = km_from(loc.latitude, loc.longitude)
    parent = db.execute(select(m.City, d).where(m.City.company_id == company_id, m.City.is_active, m.City.kind.in_(TOWNS), func.lower(m.City.state) == loc.state.lower())
                        .order_by(d).limit(1)).first()
    row = m.City(company_id=company_id, name=name, kind='area', district=loc.district, state=loc.state, pincode=loc.pincode, aliases=[loc.pincode],
                 parent_id=parent[0].id if parent and parent[1] <= AREA_PARENT_KM else None, latitude=loc.latitude, longitude=loc.longitude, is_active=True, version=1)
    db.add(row); db.flush()
    return row


def place_row(db, city):
    """One place in the pickers' form (not compact)."""
    parent = db.get(m.City, city.parent_id) if city.parent_id else None
    return {'id': city.id, 'name': city.name, 'kind': city.kind, 'district': city.district, 'state': city.state, 'parent': parent.name if parent else '', 'aliases': city.aliases or [], 'parent_id': str(parent.id) if parent else ''}


class PlaceNames(dict):
    """{place id: name}, looked up only for the ids asked for (there are thousands of places)."""
    def __init__(self, db): super().__init__(); self.db = db
    def __missing__(self, key):
        row = self.db.get(m.City, key) if key else None
        self[key] = row.name if row else ''
        return self[key]
    def get(self, key, default=''): return self[key] or default


def places_with_parents(db, ids):
    """The places with these ids, and their parent towns (for labels like Redi (Vengurla))."""
    ids = [uuid.UUID(x) if isinstance(x, str) else x for x in ids if x]
    rows = list(db.scalars(select(m.City).where(m.City.id.in_(ids)))) if ids else []
    parents = [x.parent_id for x in rows if x.parent_id and x.parent_id not in ids]
    return rows + (list(db.scalars(select(m.City).where(m.City.id.in_(parents)))) if parents else [])


def place_label(city, cities=None):
    """Redi (Vengurla), or just the name for a city or town."""
    if not city.parent_id: return city.name
    parent = next((x for x in cities if x.id == city.parent_id), None) if cities is not None else None
    return f'{city.name} ({parent.name})' if parent else city.name


def setup_out(db, company_id):
    settings = ensure_setup(db, company_id)
    cities = list(db.scalars(select(m.City).where(m.City.company_id == company_id).order_by(m.City.name)))
    services = db.scalars(select(m.Service).where(m.Service.company_id == company_id).order_by(m.Service.category, m.Service.name))
    accounts = {a.id: a for a in db.scalars(select(m.Account).where(m.Account.company_id == company_id, m.Account.id.in_(
        [x.proposed_by for x in cities if x.proposed_by])))} if any(x.proposed_by for x in cities) else {}
    names = {x.id: x.name for x in cities}
    def by(x): a = accounts.get(x.proposed_by) or (db.get(m.Account, x.proposed_by) if x.proposed_by else None); return (a.trade_name or a.legal_name) if a else ''
    return c.encode({'categories': CATEGORIES, 'models': MODELS, 'kinds': KINDS, 'settings': settings_out(settings),
                     'services': [{**service_out(s), 'proposed_by': by(s)} for s in services],
                     'cities': [{**city_out(x, names), 'proposed_by': by(x)} for x in cities], 'offers': offers_out(db, company_id)})


def offers_out(db, company_id):
    used = dict(db.execute(select(m.Subscription.offer_id, func.count(func.distinct(m.Subscription.account_id))).where(m.Subscription.company_id == company_id, m.Subscription.offer_id.is_not(None))
                           .group_by(m.Subscription.offer_id)).all())
    return [{**{k: getattr(o, k) for k in ('id', 'name', 'free_months', 'max_providers', 'starts_on', 'ends_on', 'is_active', 'version')}, 'used': used.get(o.id, 0)}
            for o in db.scalars(select(m.Offer).where(m.Offer.company_id == company_id).order_by(m.Offer.starts_on.desc(), m.Offer.created_at.desc()))]


def same_city(db, company_id, names, exclude: uuid.UUID | None = None, state='', district=''):
    """A place in the same state and district (or anywhere in the state when no district is given, or a place with none)
    whose name or other spelling already uses one of these names.
    (Places in other districts may share a name: there is a Pali in Raigad and another in Ratnagiri.)"""
    wanted = {n.strip().lower() for n in names if n.strip()}
    q = select(m.City).where(m.City.company_id == company_id, m.City.proposal != 'declined')
    if state: q = q.where(func.lower(m.City.state) == state.lower())
    if state and district: q = q.where(func.lower(m.City.district).in_((district.lower(), '')))   # no district given: anywhere in the state
    for x in db.scalars(q):
        if x.id != exclude and wanted & {x.name.lower(), *(a.lower() for a in x.aliases)}: return x
    return None


def served_places(db, company_id):
    """{place id: set of service ids} for places at least one approved, active provider serves."""
    out: dict = {}
    for a in db.scalars(select(m.Account).where(m.Account.company_id == company_id, m.Account.status == 'active', m.Account.provider_status == 'approved')):
        for place in a.city_ids or []:
            out.setdefault(place, set()).update(a.service_ids or [])
    return out
