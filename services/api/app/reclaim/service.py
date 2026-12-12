"""RECLAIM setup rules shared by the staff screens and the portal."""
import uuid
from math import asin, cos, radians, sin, sqrt
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from app.db.models import utcnow
from app.sales import common as c
from . import models as m

CATEGORIES = {'business': 'Business services', 'temple': 'Temple services on your behalf', 'ancestral': 'Ancestral rites',
              'shanti': 'Dosh and shanti poojas', 'home': 'Home ceremonies', 'family': 'Family care', 'other': 'Other services'}
MODELS = {'commission': 'RECLAIM commission; paid through RECLAIM', 'subscription': 'Provider subscription; paid through RECLAIM without commission'}
RITUAL_RULES = ['Only priests whose training RECLAIM has checked.', 'Photos or video only where the temple allows it, and only with consent.',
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
    return db.get(m.Settings, company_id)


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
def service_out(s): return {k: getattr(s, k) for k in ('id', 'code', 'name', 'description', 'rules', 'category', 'model', 'is_active', 'version')}


def city_out(city, cities=()):
    return {**{k: getattr(city, k) for k in ('id', 'name', 'state', 'aliases', 'latitude', 'longitude', 'is_active', 'version')},
            'nearest': [{'name': o.name, 'km': km} for o, km in nearest(city, cities)[:3]]}


def setup_out(db, company_id):
    settings = ensure_setup(db, company_id)
    cities = list(db.scalars(select(m.City).where(m.City.company_id == company_id).order_by(m.City.name)))
    services = db.scalars(select(m.Service).where(m.Service.company_id == company_id).order_by(m.Service.category, m.Service.name))
    return c.encode({'categories': CATEGORIES, 'models': MODELS, 'settings': settings_out(settings), 'services': [service_out(s) for s in services],
                     'cities': [city_out(x, cities) for x in cities], 'offers': offers_out(db, company_id)})


def offers_out(db, company_id):
    used = dict(db.execute(select(m.Subscription.offer_id, func.count(func.distinct(m.Subscription.account_id))).where(m.Subscription.company_id == company_id, m.Subscription.offer_id.is_not(None))
                           .group_by(m.Subscription.offer_id)).all())
    return [{**{k: getattr(o, k) for k in ('id', 'name', 'free_months', 'max_providers', 'starts_on', 'ends_on', 'is_active', 'version')}, 'used': used.get(o.id, 0)}
            for o in db.scalars(select(m.Offer).where(m.Offer.company_id == company_id).order_by(m.Offer.starts_on.desc(), m.Offer.created_at.desc()))]


def same_city(db, company_id, names, exclude: uuid.UUID | None = None):
    """A city whose name or other spelling already uses one of these names."""
    wanted = {n.strip().lower() for n in names if n.strip()}
    for x in db.scalars(select(m.City).where(m.City.company_id == company_id)):
        if x.id != exclude and wanted & {x.name.lower(), *(a.lower() for a in x.aliases)}: return x
    return None
