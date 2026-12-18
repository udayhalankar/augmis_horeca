"""RECLAIM API. Staff use /reclaim/admin; requesters and providers can reach only /reclaim/portal
(enforced for every request in app.api.dependencies.current_user)."""
import re
import uuid
from datetime import date
from typing import Literal
from decimal import Decimal
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit, check_version, company_record
from app.sales import common as c
from app.services.access import permission_codes
from . import models as m, service as v

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM'])
view, manage, portal = require_permission('reclaim.view'), require_permission('reclaim.manage'), require_permission('reclaim.portal')


class SettingsInput(Input):
    is_open: bool
    commission_percent: Decimal = Field(ge=0, le=50, max_digits=5, decimal_places=2)
    review_days: int = Field(ge=2, le=30)
    reminder_days: list[int] = Field(max_length=5)
    provider_response_hours: int = Field(ge=1, le=168)
    auto_approve: bool = True
    subscription_fee: Decimal = Field(default=Decimal('499'), ge=0, le=100000, max_digits=10, decimal_places=2)
    version: int

    @model_validator(mode='after')
    def reminders_inside_review(self):
        if any(d < 1 or d >= self.review_days for d in self.reminder_days): raise ValueError('Reminders must fall before the review time ends')
        self.reminder_days = sorted(set(self.reminder_days))
        return self


class ServiceInput(Input):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=10, max_length=2000)
    rules: list[str] = Field(min_length=1, max_length=12)
    category: Literal['business', 'temple', 'ancestral', 'shanti', 'home', 'family', 'other'] = 'business'
    model: Literal['commission', 'subscription'] = 'commission'
    is_active: bool
    version: int | None = None

    @field_validator('rules')
    @classmethod
    def tidy(cls, value):
        out = [r.strip() for r in value if r.strip()]
        if not out: raise ValueError('Keep at least one safety rule')
        if any(len(r) > 300 for r in out): raise ValueError('Keep each rule under 300 characters')
        return out


class CityInput(Input):
    name: str = Field(min_length=2, max_length=120)
    state: str = Field(min_length=2, max_length=80)
    district: str = Field(default='', max_length=80)
    kind: Literal['city', 'town', 'area', 'temple'] = 'city'
    parent_id: uuid.UUID | None = None                 # for an area: the town or city it is in
    aliases: list[str] = Field(default_factory=list, max_length=8)
    latitude: Decimal = Field(ge=6, le=38, decimal_places=5)
    longitude: Decimal = Field(ge=68, le=98, decimal_places=5)
    is_active: bool = True
    version: int | None = None

    @field_validator('aliases')
    @classmethod
    def tidy(cls, value): return list(dict.fromkeys(a.strip()[:120] for a in value if a.strip()))


@router.get('/admin/setup')
def setup(user: User = Depends(view), db: Session = Depends(get_db)):
    return {**v.setup_out(db, user.company_id), 'can_manage': 'reclaim.manage' in permission_codes(user)}


def keep_open(db, user):
    """While RECLAIM is open it must offer at least one service in at least one city."""
    for model, label in ((m.Service, 'service'), (m.City, 'city')):
        if not db.scalar(select(model.id).where(model.company_id == user.company_id, model.is_active).limit(1)):
            fail(409, 'reclaim_not_ready', f'SevaSutra needs at least one active {label} while it is open.')


@router.put('/admin/settings')
def save_settings(data: SettingsInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    v.ensure_setup(db, user.company_id); c.lock(db, user)
    row = db.scalar(select(m.Settings).where(m.Settings.company_id == user.company_id).with_for_update().execution_options(populate_existing=True))
    check_version(row, data.version); before = v.settings_out(row)
    if data.is_open:
        keep_open(db, user)
        if db.scalar(select(m.Settings.company_id).where(m.Settings.is_open, m.Settings.company_id != user.company_id)):
            fail(409, 'reclaim_open_elsewhere', 'SevaSutra is already open for another company. Only one company can run it.')
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(row, key, value)
    row.version += 1; db.flush(); db.refresh(row)
    audit(db, user, request.state.request_id, 'reclaim.settings.updated', 'reclaim_settings', user.company_id, before, v.settings_out(row)); db.commit()
    return c.encode(v.settings_out(row))


@router.post('/admin/services')
def create_service(data: ServiceInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    """A new service. Its code comes from the name and never changes, so cases and providers keep pointing at it."""
    v.ensure_setup(db, user.company_id); c.lock(db, user)
    if db.scalar(select(m.Service.id).where(m.Service.company_id == user.company_id, func.lower(m.Service.name) == data.name.lower())):
        fail(409, 'service_exists', 'A service with this name already exists.')
    base = re.sub(r'[^a-z0-9]+', '-', data.name.lower()).strip('-')[:32] or 'service'; code, n = base, 2
    while db.scalar(select(m.Service.id).where(m.Service.company_id == user.company_id, m.Service.code == code)): code, n = f'{base}-{n}', n + 1
    row = m.Service(company_id=user.company_id, code=code, version=1, **data.model_dump(exclude={'version'}))
    db.add(row); db.flush(); db.refresh(row)
    audit(db, user, request.state.request_id, 'reclaim.service.created', 'reclaim_services', row.id, None, v.service_out(row)); db.commit()
    return c.encode(v.service_out(row))


@router.put('/admin/services/{ident}')
def save_service(ident: uuid.UUID, data: ServiceInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    c.lock(db, user)
    row = company_record(db, m.Service, ident, user.company_id, lock=True); check_version(row, data.version); before = v.service_out(row)
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(row, key, value)
    row.version += 1; db.flush(); db.refresh(row)
    if db.get(m.Settings, user.company_id).is_open: keep_open(db, user)
    audit(db, user, request.state.request_id, 'reclaim.service.updated', 'reclaim_services', row.id, before, v.service_out(row)); db.commit()
    return c.encode(v.service_out(row))


def check_parent(db, company_id, data, own_id=None):
    """An area belongs to a city or town in the same state; cities and towns belong to nobody."""
    if data.kind not in ('area', 'temple'): data.parent_id = None; return
    if not data.parent_id: return
    up = db.get(m.City, data.parent_id)
    if not up or up.company_id != company_id or up.id == own_id or up.kind not in v.TOWNS or up.state.lower() != data.state.lower():
        fail(422, 'parent_invalid', 'Choose the city or town in the same state that this area belongs to.')


def save_city(db, user, request, data, ident=None):
    v.ensure_setup(db, user.company_id); c.lock(db, user)
    row = company_record(db, m.City, ident, user.company_id, lock=True) if ident else None
    if row: check_version(row, data.version)
    check_parent(db, user.company_id, data, row.id if row else None)
    clash = v.same_city(db, user.company_id, [data.name, *data.aliases], row.id if row else None, data.state, data.district)
    if clash: fail(409, 'city_exists', f'{clash.name} already uses this name or spelling in {data.district or data.state}.')
    before = v.city_out(row) if row else None
    if not row: row = m.City(company_id=user.company_id, version=0); db.add(row)
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(row, key, value)
    row.version += 1; db.flush(); db.refresh(row)
    if db.get(m.Settings, user.company_id).is_open: keep_open(db, user)
    audit(db, user, request.state.request_id, 'reclaim.city.updated' if ident else 'reclaim.city.created', 'reclaim_cities', row.id, before, v.city_out(row)); db.commit()
    return c.encode(v.city_out(row))


@router.post('/admin/cities')
def create_city(data: CityInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_city(db, user, request, data)


@router.put('/admin/cities/{ident}')
def update_city(ident: uuid.UUID, data: CityInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_city(db, user, request, data, ident)


class Proposal(Input):
    action: Literal['approve', 'decline']
    note: str = Field(default='', max_length=1000)
    model: Literal['commission', 'subscription'] = 'commission'     # services: how it is paid, once approved
    version: int

    @model_validator(mode='after')
    def reason_given(self):
        if self.action == 'decline' and len(self.note.strip()) < 10: raise ValueError('Give a reason of at least 10 characters; the provider sees it')
        return self


def decide_proposal(db, user, request, model, ident, data, field):
    """Approve or decline what a provider suggested. Approved, it joins RECLAIM's list for every provider, and the provider who
    suggested it gets it in their own list."""
    c.lock(db, user)
    row = company_record(db, model, ident, user.company_id, lock=True); check_version(row, data.version)
    if row.proposal != 'pending': fail(409, 'invalid_status', 'This suggestion has already been decided.')
    row.proposal, row.proposal_note, row.is_active = ('approved' if data.action == 'approve' else 'declined'), data.note.strip(), data.action == 'approve'
    if model is m.Service and data.action == 'approve': row.model = data.model
    row.version += 1
    a = db.get(m.Account, row.proposed_by) if row.proposed_by else None
    if a and data.action == 'approve' and a.provider_status in ('pending', 'approved', 'returned', 'none'):
        setattr(a, field, sorted({*(getattr(a, field) or []), str(row.id)})); a.version += 1
    db.flush()
    kind = 'service' if model is m.Service else 'city'
    out = v.service_out(row) if model is m.Service else v.city_out(row)
    audit(db, user, request.state.request_id, f'reclaim.{kind}.suggestion_{data.action}', f'reclaim_{"services" if kind == "service" else "cities"}', row.id, None, out)
    if a:
        from . import notify
        notify.suggestion(db, a, row.name, kind, data.action, data.note.strip())
    db.commit()
    return c.encode(out)


@router.post('/admin/services/{ident}/proposal')
def decide_service(ident: uuid.UUID, data: Proposal, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return decide_proposal(db, user, request, m.Service, ident, data, 'service_ids')


@router.post('/admin/cities/{ident}/proposal')
def decide_city(ident: uuid.UUID, data: Proposal, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return decide_proposal(db, user, request, m.City, ident, data, 'city_ids')


class PlaceRows(Input):
    rows: list[CityInput] = Field(min_length=1, max_length=500)


@router.post('/admin/cities/import')
def import_cities(data: PlaceRows, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Add many places at once (pasted from a sheet). Places already listed are skipped, not changed. Areas name their town in 'parent'."""
    v.ensure_setup(db, user.company_id); c.lock(db, user)
    added, skipped = [], []
    for row in data.rows:
        if v.same_city(db, user.company_id, [row.name], None, row.state, row.district): skipped.append(row.name); continue
        check_parent(db, user.company_id, row)
        place = m.City(company_id=user.company_id, version=1, **row.model_dump(exclude={'version'}))
        db.add(place); db.flush(); added.append(place.name)
    audit(db, user, request.state.request_id, 'reclaim.city.imported', 'reclaim_cities', user.company_id, None, {'added': added, 'skipped': skipped}); db.commit()
    return {'added': len(added), 'skipped': skipped}


class OfferInput(Input):
    name: str = Field(min_length=3, max_length=120)
    free_months: int = Field(ge=1, le=36)
    max_providers: int | None = Field(default=None, ge=1, le=1_000_000)
    starts_on: date
    ends_on: date | None = None
    is_active: bool = True
    version: int | None = None

    @model_validator(mode='after')
    def dates_in_order(self):
        if self.ends_on and self.ends_on < self.starts_on: raise ValueError('The offer must end on or after its start')
        return self


def save_offer(db, user, request, data, ident=None):
    v.ensure_setup(db, user.company_id); c.lock(db, user)
    row = company_record(db, m.Offer, ident, user.company_id, lock=True) if ident else None
    if row: check_version(row, data.version)
    before = v.offers_out(db, user.company_id) if row else None
    if not row: row = m.Offer(company_id=user.company_id, version=0); db.add(row)
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(row, key, value)
    row.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.offer.updated' if ident else 'reclaim.offer.created', 'reclaim_offers', row.id,
          None, {k: getattr(row, k) for k in ('name', 'free_months', 'max_providers', 'starts_on', 'ends_on', 'is_active')}); db.commit()
    return c.encode(next(o for o in v.offers_out(db, user.company_id) if o['id'] == row.id))


@router.post('/admin/offers')
def create_offer(data: OfferInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Free months for newly approved providers, e.g. "First 1000 providers: 12 months free"."""
    return save_offer(db, user, request, data)


@router.put('/admin/offers/{ident}')
def update_offer(ident: uuid.UUID, data: OfferInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_offer(db, user, request, data, ident)


@router.get('/portal/places')
def portal_places(response: Response, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Every listed place, for the pickers."""
    v.ensure_setup(db, user.company_id)
    response.headers['Cache-Control'] = 'private, max-age=300'
    return c.encode(v.places_out(db, user.company_id))


@router.get('/portal/places/search')
def portal_search_places(q: str = Query(min_length=2, max_length=60), user: User = Depends(portal), db: Session = Depends(get_db)):
    """Temples, and areas by post office (name or PIN), not yet in the place list."""
    return c.encode({'items': v.search_places(db, user.company_id, q)})


@router.get('/portal/places/{place_id}/temples')
def temples_near(place_id: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Temples within 25 km of a place, best known first: suggestions for "Area or temple" on a request."""
    p = db.get(m.City, place_id)
    if not p or p.company_id != user.company_id or p.latitude is None: return c.encode({'items': []})
    from math import cos, radians
    lat, lng = float(p.latitude), float(p.longitude); dlat, dlng = 25 / 111, 25 / (111 * max(cos(radians(lat)), 0.2))
    rows = db.execute(select(m.Temple.name, m.Temple.near).where(m.Temple.latitude.between(lat - dlat, lat + dlat), m.Temple.longitude.between(lng - dlng, lng + dlng))
                      .order_by(m.Temple.fame.desc(), m.Temple.name).limit(400)).all()
    seen, out = set(), []
    for name, near in rows:
        if name.lower() not in seen: seen.add(name.lower()); out.append({'name': name, 'near': near})
    return c.encode({'items': out[:300]})


class Adopt(Input):
    """A post office area or a temple from the shared lists: exactly one of the two."""
    locality_id: int | None = Field(default=None, gt=0)
    temple_id: int | None = Field(default=None, gt=0)

    @model_validator(mode='after')
    def one(self):
        if (self.locality_id is None) == (self.temple_id is None): raise ValueError('Choose one area or one temple')
        return self


@router.post('/portal/places/adopt')
def portal_adopt_place(data: Adopt, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Adds an area from the post office list, or a temple, to the place list (or finds it there), so it can be chosen."""
    c.lock(db, user); row = v.adopt_place(db, user.company_id, data.locality_id, data.temple_id)
    if not row: fail(404, 'record_not_found', 'This place is not in the list.')
    out = v.place_row(db, row); db.commit()
    return c.encode(out)


@router.get('/portal/me')
def me(user: User = Depends(portal), db: Session = Depends(get_db)):
    """What a signed-in person may know: their account and what it can do, and RECLAIM's services and cities. Never commission."""
    from .accounts import PROVIDER_TEXT, SUSPENDED_TEXT, has_selfie, membership, name_of
    from .cases import ATTENDANTS, NEEDS, PLACE_TYPES
    member, account = membership(db, user); settings = v.ensure_setup(db, user.company_id)
    services = db.scalars(select(m.Service).where(m.Service.company_id == user.company_id, m.Service.is_active).order_by(m.Service.category, m.Service.name))
    owner = member.role == 'owner'
    return c.encode({'full_name': user.full_name, 'email': user.email, 'is_open': settings.is_open,
            'account': {'code': account.code, 'name': name_of(account), 'holder': account.holder, 'status': account.status, 'provider_status': account.provider_status,
                        'role': member.role, 'status_text': SUSPENDED_TEXT if account.status == 'suspended' else PROVIDER_TEXT.get(account.provider_status, ''),
                        'review_note': account.review_note if account.provider_status in ('returned', 'rejected') or account.status == 'suspended' else ''},
            'has_photo': has_selfie(db, account), 'country': account.country,
            'can_request': account.status == 'active', 'can_offer': account.status == 'active' and account.provider_status == 'approved',
            'can_apply': owner and account.status == 'active' and account.provider_status in ('none', 'returned', 'rejected'),
            'categories': v.CATEGORIES,
            'services': [v.service_text(s, ('id', 'code', 'name', 'description', 'rules', 'category', 'model')) for s in services],
            'care': {'place_types': PLACE_TYPES, 'needs': NEEDS, 'attendants': ATTENDANTS},   # family care request choices
            'kinds': v.KINDS,   # the place list itself comes from /portal/places (several thousand places)
            # places someone serves, with the services offered there: requesters choose only from these
            'served': {place: sorted(ids) for place, ids in v.served_places(db, user.company_id).items()}})
