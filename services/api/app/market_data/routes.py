"""Market data uploads: India Post offices (pincodes) and restaurant and hotel lists for sales planning."""
import re
from typing import Any
from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from . import models as m
from .cities import CITIES, PEOPLE_PER_TERRITORY, grade
from .pincodes import fill_missing
from .tidy import merge_duplicates, refresh_territory_counts
from .territories import generate as generate_territories
from .sheets import SheetError, key, read_rows

router = APIRouter(prefix='/api/v1/market-data', tags=['Market data'])
# Market data, places and territory planning sit under Business Intelligence: administrators only.
# Post offices are shared by every company, so loading them stays with the platform owner.
owner = require_permission('platform.owner.manage')
view = manage = require_permission('bi.access')

MAX_FILE = 30 * 1024 * 1024
PIN = re.compile(r'^[1-9]\d{5}$')
OFFICE_COLUMNS = {'officename', 'pincode'}
OUTLET_FIELDS = ('id', 'name', 'kind', 'cuisines', 'diet', 'locality', 'city', 'state', 'pincode', 'address', 'lat', 'lon',
                 'hours', 'cost_for_two', 'price_band', 'menu_items', 'url')


def text(value: object, limit: int) -> str:
    if value is None:
        return ''
    s = re.sub(r'\s+', ' ', str(value)).strip()
    return '' if s.upper() in ('NA', 'N/A', 'NULL', 'NONE') else s[:limit]


def pincode(value: object) -> str | None:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = text(value, 10).replace(' ', '')
    return s if PIN.match(s) else None


EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
PHONE = re.compile(r'\+?[0-9][0-9 ()-]{6,}[0-9]')


def phones(value: object) -> str:
    """Phone numbers as '+91 80 1234 5678, ...': digits, spaces and a leading + only; anything else is dropped."""
    found = [re.sub(r'[ ()-]+', ' ', p).strip() for p in PHONE.findall(text(value, 500))]
    return ', '.join(dict.fromkeys(found))[:100]


def emails(value: object) -> str:
    return ', '.join(dict.fromkeys(e.lower() for e in EMAIL.findall(text(value, 1000))))[:200]


def website(value: object) -> str:
    s = text(value, 500).split(' ')[0] if value else ''
    return s if re.match(r'^https?://[^\s]+$', s, re.I) else ''


def first(r: dict[str, Any], *names: str) -> object:
    return next((r[n] for n in names if r.get(n) not in (None, '')), None)


def number(value: object, low: float, high: float) -> float | None:
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return n if low <= n <= high and n == n else None


def whole(value: object, low: int, high: int) -> int | None:
    n = number(value, low, high)
    return int(n) if n is not None else None


@router.get('/summary')
def summary(user: User = Depends(view), db: Session = Depends(get_db)):
    offices = db.execute(select(func.count(), func.count(func.distinct(m.PostOffice.pincode)), func.count(func.distinct(m.PostOffice.state)),
                                func.max(m.PostOffice.updated_at))).one()
    O = m.MarketOutlet
    cities = db.execute(select(O.city, func.count(), func.count(O.pincode), func.max(O.updated_at), func.count().filter(O.pincode_source == 'address'),
                               func.count().filter(O.pincode_source == 'nearby'))
                        .where(m.MarketOutlet.company_id == user.company_id, m.MarketOutlet.is_active).group_by(m.MarketOutlet.city).order_by(func.count().desc())).all()
    A = m.PincodeArea
    areas = db.execute(select(func.count(), func.coalesce(func.sum(A.population), 0), func.max(A.population_year), func.max(A.updated_at))).one()
    return {'post_offices': {'offices': offices[0], 'pincodes': offices[1], 'states': offices[2], 'updated_at': offices[3]},
            'pincode_areas': {'pincodes': areas[0], 'population': int(areas[1]), 'year': areas[2], 'updated_at': areas[3]},
            'outlets': [{'city': c or 'Not given', 'count': n, 'with_pincode': p, 'updated_at': u, 'from_address': a, 'from_nearby': nb} for c, n, p, u, a, nb in cities],
            'outlet_total': sum(r[1] for r in cities)}


@router.post('/outlets/fill-pincodes')
def fill_pincodes(user: User = Depends(manage), db: Session = Depends(get_db)):
    """Tidy uploaded places: fill in missing pincodes (from the address text, or from nearby places with a known pincode),
    merge duplicate outlets, and recount the outlets in each territory."""
    filled = fill_missing(db, user.company_id)
    merged = merge_duplicates(db, user.company_id)
    refresh_territory_counts(db, user.company_id)
    return {**filled, 'merged': merged}


@router.post('/post-offices/import')
async def import_post_offices(file: UploadFile = File(), user: User = Depends(owner), db: Session = Depends(get_db)):
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        fail(413, 'file_too_large', 'Upload a file of 30 MB or less.')
    try:
        sheet, rows = read_rows(data, file.filename or '', OFFICE_COLUMNS)
        saved = skipped = 0
        batch: dict[tuple[str, str], dict[str, Any]] = {}

        def flush():
            nonlocal saved
            if not batch:
                return
            stmt = insert(m.PostOffice).values(list(batch.values()))
            db.execute(stmt.on_conflict_do_update(constraint='uq_ref_post_office', set_={
                c: stmt.excluded[c] for c in ('office_type', 'delivery', 'division', 'region', 'circle', 'district', 'state', 'latitude', 'longitude', 'updated_at')}))
            saved += len(batch)
            batch.clear()

        now = utcnow()
        for r in rows:
            pin, name = pincode(r.get('pincode')), text(r.get('officename'), 150)
            if not pin or not name:
                skipped += 1
                continue
            batch[(pin, name)] = {'pincode': pin, 'office_name': name, 'office_type': text(r.get('officetype'), 10), 'delivery': text(r.get('delivery'), 20),
                                  'division': text(r.get('divisionname'), 100), 'region': text(r.get('regionname'), 100), 'circle': text(r.get('circlename'), 100),
                                  'district': text(r.get('district'), 100).title(), 'state': text(r.get('statename'), 100).title(),
                                  'latitude': number(r.get('latitude'), 6, 38), 'longitude': number(r.get('longitude'), 68, 98), 'updated_at': now}
            if len(batch) >= 4000:
                flush()
        flush()
    except SheetError as exc:
        db.rollback()
        fail(422, 'unreadable_file', str(exc))
    db.commit()
    return {'sheet': sheet, 'saved': saved, 'skipped': skipped}


class OutletBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=1000)


@router.post('/outlets/batch')
def save_outlets(data: OutletBatch, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Save one batch of restaurant rows read from an uploaded CSV. The page sends a large file in batches so it can show progress."""
    rows: dict[str, dict[str, Any]] = {}
    problems = []
    now = utcnow()
    for i, raw in enumerate(data.rows):
        r = {key(k): v for k, v in raw.items()}
        source, name = text(r.get('id'), 40), text(r.get('name'), 250)
        if not source or not name:
            problems.append({'row': i, 'reason': 'No id or name'})
            continue
        rows[source] = {'company_id': user.company_id, 'source_id': source, 'name': name, 'kind': text(r.get('kind'), 50), 'cuisines': text(r.get('cuisines'), 2000),
                        'diet': text(r.get('diet'), 100), 'locality': text(r.get('locality'), 150), 'city': text(r.get('city'), 100), 'state': text(r.get('state'), 100),
                        'pincode': (pin := pincode(r.get('pincode'))), 'pincode_source': 'file' if pin else '', 'address': text(r.get('address'), 2000), 'latitude': number(r.get('lat'), -90, 90),
                        'longitude': number(r.get('lon'), -180, 180), 'hours': text(r.get('hours'), 300), 'cost_for_two': whole(r.get('costfortwo'), 0, 10_000_000),
                        'price_band': whole(r.get('priceband'), 0, 9), 'menu_items': text(r.get('menuitems'), 10000), 'url': text(r.get('url'), 500),
                        'phone': phones(first(r, 'phone', 'phones', 'mobile', 'phonenumber', 'contact')), 'email': emails(first(r, 'email', 'emails', 'emailid')),
                        'website': website(first(r, 'website', 'websites', 'web')), 'updated_at': now}
    if rows:
        stmt = insert(m.MarketOutlet).values(list(rows.values()))
        O = m.MarketOutlet
        given = stmt.excluded.pincode.is_not(None)   # a file without a pincode keeps one filled in earlier
        db.execute(stmt.on_conflict_do_update(constraint='uq_market_outlet_source', where=O.manual_edit.is_(False), set_={
            'email_status': case((func.coalesce(func.nullif(stmt.excluded.email, ''), O.email) == O.email, O.email_status), else_=''),
            **{c: stmt.excluded[c] for c in ('name', 'kind', 'cuisines', 'diet', 'locality', 'city', 'state', 'address', 'latitude', 'longitude',
                                             'hours', 'cost_for_two', 'price_band', 'menu_items', 'url', 'updated_at')},
            **{c: func.coalesce(func.nullif(stmt.excluded[c], ''), getattr(O, c)) for c in ('phone', 'email', 'website')},   # a file without them keeps earlier ones
            'pincode': func.coalesce(stmt.excluded.pincode, O.pincode),
            'pincode_source': case((given, 'file'), else_=O.pincode_source),
            'pincode_confidence': case((given, None), else_=O.pincode_confidence)}))
        db.commit()
    return {'saved': len(rows), 'skipped': len(problems), 'problems': problems[:20]}


def source_of(source_id: str) -> str:
    """Where a place came from, for the credit shown next to it."""
    if source_id.startswith('NIDHI-'):
        return 'Ministry of Tourism (NIDHI)'
    return 'IndiaRestros' if source_id.startswith('IRR-') else 'Overture Maps' if source_id.startswith('OVT-') else 'Uploaded'


@router.get('/post-offices')
def find_post_offices(q: str = Query(min_length=2, max_length=100), user: User = Depends(view), db: Session = Depends(get_db)):
    s = q.strip()
    cond = m.PostOffice.pincode.startswith(s) if s.isdigit() else or_(m.PostOffice.office_name.ilike(f'%{s}%'), m.PostOffice.district.ilike(f'%{s}%'))
    rows = db.scalars(select(m.PostOffice).where(cond).order_by(m.PostOffice.pincode, m.PostOffice.office_name).limit(50)).all()
    return [{'pincode': p.pincode, 'office_name': p.office_name, 'office_type': p.office_type, 'district': p.district, 'state': p.state,
             'latitude': p.latitude, 'longitude': p.longitude} for p in rows]


@router.get('/territories/cities')
def territory_cities(user: User = Depends(view), db: Session = Depends(get_db)):
    """Cities with their grade, people per territory and the territories proposed so far."""
    T = m.MarketTerritory
    made = {c: (n, p, o, u) for c, n, p, o, u in db.execute(
        select(T.city, func.count(), func.sum(T.population), func.sum(T.outlets), func.max(T.created_at))
        .where(T.company_id == user.company_id).group_by(T.city))}
    rows = []
    for name, code, population, _ in CITIES:
        g = grade(population)
        n, people, outlets, created = made.get(name, (0, 0, 0, None))
        rows.append({'city': name, 'code': code, 'grade': g, 'population': population, 'people_per_territory': PEOPLE_PER_TERRITORY[g],
                     'planned': max(1, round(population / PEOPLE_PER_TERRITORY[g])), 'territories': n, 'covered_population': int(people or 0),
                     'outlets': int(outlets or 0), 'created_at': created})
    return {'cities': rows, 'source': 'City population: worldpopulationreview.com 2026 estimates. Pincode population: GHSL 2025 (EC JRC).'}


@router.post('/territories/generate')
def make_territories(user: User = Depends(manage), db: Session = Depends(get_db)):
    """Replace this company's proposed territories with a fresh plan from pincode populations."""
    if not db.scalar(select(func.count()).select_from(m.PincodeArea)):
        fail(409, 'pincode_areas_missing', 'Load pincode areas with population first.')
    return generate_territories(db, user.company_id)


@router.get('/territories')
def list_territories(city: str = Query(max_length=100), user: User = Depends(view), db: Session = Depends(get_db)):
    T, P = m.MarketTerritory, m.MarketTerritoryPincode
    pins: dict[Any, list[str]] = {}
    for tid, pin in db.execute(select(P.territory_id, P.pincode).join(T, T.id == P.territory_id)
                               .where(T.company_id == user.company_id, T.city == city).order_by(P.pincode)):
        pins.setdefault(tid, []).append(pin)
    rows = db.scalars(select(T).where(T.company_id == user.company_id, T.city == city).order_by(T.code)).all()
    return {'items': [{'id': t.id, 'code': t.code, 'name': t.name, 'grade': t.grade, 'population': t.population, 'outlets': t.outlets,
                       'pincode_count': t.pincode_count, 'area_km2': t.area_km2, 'latitude': t.latitude, 'longitude': t.longitude,
                       'colour': t.colour, 'people_per_territory': PEOPLE_PER_TERRITORY[t.grade], 'pincodes': pins.get(t.id, [])} for t in rows]}


@router.get('/territories/map')
def territory_map(city: str = Query(max_length=100), user: User = Depends(view), db: Session = Depends(get_db)):
    """Pincode outlines of one city's territories, as GeoJSON for the map."""
    T, P, A = m.MarketTerritory, m.MarketTerritoryPincode, m.PincodeArea
    rows = db.execute(select(A.pincode, A.boundary, A.population, A.offices, A.approximate, T.code, T.name, T.colour)
                      .join(P, P.pincode == A.pincode).join(T, T.id == P.territory_id)
                      .where(P.company_id == user.company_id, T.company_id == user.company_id, T.city == city)).all()
    O = m.MarketOutlet
    outlets = dict(db.execute(select(O.pincode, func.count()).where(O.company_id == user.company_id, O.is_active, O.pincode.in_([r[0] for r in rows]))
                              .group_by(O.pincode)).all()) if rows else {}
    features = [{'type': 'Feature', 'geometry': boundary,
                 'properties': {'pincode': pin, 'territory': code, 'territory_name': name, 'colour': colour, 'people': people or 0,
                                'outlets': outlets.get(pin, 0), 'office': (offices or [''])[0], 'approximate': approx}}
                for pin, boundary, people, offices, approx, code, name, colour in rows if boundary]
    return {'type': 'FeatureCollection', 'features': features}


@router.get('/territories/search')
def search_territories(q: str = Query(min_length=2, max_length=60), user: User = Depends(view), db: Session = Depends(get_db)):
    """Find territories by pincode, post office or area name, territory code or name, or city."""
    T, P, A = m.MarketTerritory, m.MarketTerritoryPincode, m.PincodeArea
    term = q.strip()
    like = '%' + term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    found: dict[Any, dict] = {}
    for t in db.scalars(select(T).where(T.company_id == user.company_id, or_(T.code.ilike(like), T.name.ilike(like), T.city.ilike(like)))
                        .order_by(T.city, T.code).limit(20)):
        found[t.id] = {'city': t.city, 'code': t.code, 'name': t.name, 'match': ''}
    pin_match = A.pincode.like(term + '%') if term.isdigit() else func.cast(A.offices, String).ilike(like)
    for t, pin, offices in db.execute(select(T, A.pincode, A.offices).join(P, P.territory_id == T.id).join(A, A.pincode == P.pincode)
                                      .where(T.company_id == user.company_id, P.company_id == user.company_id, pin_match)
                                      .order_by(A.pincode).limit(30)):
        names = [o for o in (offices or []) if term.isdigit() or term.lower() in str(o).lower()]
        match = pin + (' · ' + ', '.join(names[:3]) if names else '')
        if t.id in found:
            found[t.id]['match'] = found[t.id]['match'] or match
        else:
            found[t.id] = {'city': t.city, 'code': t.code, 'name': t.name, 'match': match}
    return {'items': list(found.values())[:30]}


@router.get('/territories/{code}/outlets')
def territory_outlets(code: str, q: str = Query('', max_length=100), kind: str = Query('', max_length=40), page: int = Query(1, ge=1, le=10000),
                      size: int = Query(50, ge=1, le=10000), user: User = Depends(view), db: Session = Depends(get_db)):
    """Restaurants and other food places inside one territory (by pincode), with counts per kind."""
    T, P, O = m.MarketTerritory, m.MarketTerritoryPincode, m.MarketOutlet
    territory = db.scalar(select(T).where(T.company_id == user.company_id, T.code == code))
    if not territory:
        fail(404, 'territory_missing', 'Territory not found.')
    pins = select(P.pincode).where(P.company_id == user.company_id, P.territory_id == territory.id)
    base = [O.company_id == user.company_id, O.is_active, O.pincode.in_(pins)]
    kinds = [{'kind': k or 'other', 'count': n} for k, n in db.execute(select(O.kind, func.count()).where(*base).group_by(O.kind).order_by(func.count().desc()))]
    where = list(base)
    if kind:
        where.append(O.kind == kind)
    if q.strip():
        like = '%' + q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where.append(or_(O.name.ilike(like), O.locality.ilike(like), O.cuisines.ilike(like), O.pincode == q.strip()))
    total = db.scalar(select(func.count()).select_from(O).where(*where))
    rows = db.scalars(select(O).where(*where).order_by(O.locality, O.name).offset((page - 1) * size).limit(size)).all()
    return {'territory': code, 'total': total, 'page': page, 'size': size, 'kinds': kinds,
            'items': [{'id': o.id, 'name': o.name, 'kind': o.kind, 'cuisines': o.cuisines, 'diet': o.diet, 'locality': o.locality, 'pincode': o.pincode,
                       'address': o.address, 'latitude': o.latitude, 'longitude': o.longitude, 'hours': o.hours, 'cost_for_two': o.cost_for_two,
                       'price_band': o.price_band, 'url': o.url} for o in rows]}
