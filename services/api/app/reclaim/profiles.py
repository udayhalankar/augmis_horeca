"""RECLAIM provider profiles, suggestions and reviews.

- A provider keeps a profile: an introduction, languages, experience and qualification (staff check the qualification against the
  proof; changing it later shows it as not yet checked until they look again), plus their native place, the places they serve and
  their services. A requester may open it once that provider has responded to one of their requests. Phone, address, PAN and
  documents are never on it.
- Providers may suggest a service or a place that is not listed. Staff approve or decline; approved, it is in RECLAIM's list for
  everyone and in the suggesting provider's own list.
- After the work is completed the requester may rate the provider once (1 to 5 stars and a comment); the provider may reply once.
  Staff can hide a review that breaks the rules; hidden reviews stay visible to the two sides and staff, marked as hidden."""
import re
import threading
import time
import uuid
from types import SimpleNamespace
from datetime import timedelta
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User, utcnow
from app.core.config import get_settings
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit, check_version, cipher, company_record
from app.sales import common as c
from . import models as m, notify
from .accounts import RITUAL, name_of, usable
from .contact_guard import contact_in
from .history import log
from .service import RITUAL_RULES, distance_km, place_label, places_with_parents, same_city

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM'])
portal, review_staff = require_permission('reclaim.portal'), require_permission('reclaim.review')
MAX_PENDING = 10            # suggestions waiting per provider
REVIEW_DAYS = 90            # how long after completion a requester may rate
GENERAL_RULES = ['No cash or valuables handled outside SevaSutra.', 'No promises of results.', 'Contact details are exchanged only through SevaSutra.']


def clean(text, what='text'):
    found = contact_in(text or '')
    if found: raise ValueError(f'This {what} seems to contain {found}. Keep contact details out; SevaSutra shares them when the work goes ahead.')
    return (text or '').strip()


# ---------- suggestions ----------

class ServiceSuggestion(Input):
    name: str = Field(min_length=3, max_length=120)
    category: Literal['business', 'temple', 'ancestral', 'shanti', 'home', 'family', 'other']
    description: str = Field(min_length=20, max_length=1000)

    @field_validator('description')
    @classmethod
    def no_contacts(cls, value): return clean(value, 'description')


class PlaceSuggestion(Input):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal['town', 'area'] = 'area'
    near_id: uuid.UUID                         # the listed city or town it is in, or nearest to; its position is used until staff set one
    note: str = Field(default='', max_length=300)   # e.g. "Sateri temple, 5 km south of Vengurla"
    latitude: float | None = Field(default=None, ge=6, le=38)     # from the map search; India only
    longitude: float | None = Field(default=None, ge=68, le=98)
    map_ref: str = Field(default='', max_length=40, pattern=r'^([NWR]\d{1,15})?$')   # the OpenStreetMap object, e.g. N123456

    @model_validator(mode='after')
    def both_or_neither(self):
        if (self.latitude is None) != (self.longitude is None): raise ValueError('Give both latitude and longitude, or neither.')
        return self

    @field_validator('note')
    @classmethod
    def no_contacts(cls, value): return clean(value, 'note')


def suggester(db, user):
    member, account = usable(db, user, owner=True)
    if account.country != 'IN': fail(422, 'provider_in_india', 'Providers must live in India.')
    pending = db.scalar(select(func.count()).select_from(m.Service).where(m.Service.proposed_by == account.id, m.Service.proposal == 'pending')) + \
        db.scalar(select(func.count()).select_from(m.City).where(m.City.proposed_by == account.id, m.City.proposal == 'pending'))
    if pending >= MAX_PENDING: fail(409, 'too_many_suggestions', f'You have {pending} suggestions waiting. SevaSutra will look at them first.')
    return account


def suggestions_out(db, account):
    rows = [*db.scalars(select(m.Service).where(m.Service.proposed_by == account.id).order_by(m.Service.created_at.desc())),
            *db.scalars(select(m.City).where(m.City.proposed_by == account.id).order_by(m.City.created_at.desc()))]
    return [{'id': x.id, 'kind': 'service' if isinstance(x, m.Service) else 'place', 'name': x.name, 'status': x.proposal, 'note': x.proposal_note,
             'created_at': x.created_at} for x in sorted(rows, key=lambda x: x.created_at, reverse=True)]


@router.get('/portal/suggestions')
def my_suggestions(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    return c.encode({'items': suggestions_out(db, account)})


@router.post('/portal/suggestions/service')
def suggest_service(data: ServiceSuggestion, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account = suggester(db, user); c.lock(db, user)
    if db.scalar(select(m.Service.id).where(m.Service.company_id == account.company_id, func.lower(m.Service.name) == data.name.lower(), m.Service.proposal != 'declined')):
        fail(409, 'service_exists', 'SevaSutra already lists this service, or someone has suggested it. Look for it in the list.')
    base = re.sub(r'[^a-z0-9]+', '-', data.name.lower()).strip('-')[:32] or 'service'; code, n = base, 2
    while db.scalar(select(m.Service.id).where(m.Service.company_id == account.company_id, m.Service.code == code)): code, n = f'{base}-{n}', n + 1
    row = m.Service(company_id=account.company_id, code=code, name=data.name.strip(), description=data.description, category=data.category,
                    rules=RITUAL_RULES if data.category in RITUAL else GENERAL_RULES, model='commission', is_active=False, version=1,
                    proposed_by=account.id, proposal='pending')
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.service.suggested', 'reclaim_services', row.id, None, {'name': row.name, 'category': row.category}); db.commit()
    return c.encode({'items': suggestions_out(db, account)})


@router.post('/portal/suggestions/place')
def suggest_place(data: PlaceSuggestion, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account = suggester(db, user); c.lock(db, user)
    near = db.get(m.City, data.near_id)
    if not near or near.company_id != account.company_id or not near.is_active: fail(422, 'place_unknown', 'Choose a listed city or town it is in or near.')
    up = near if near.kind in ('city', 'town') else (db.get(m.City, near.parent_id) if near.parent_id else None)
    if same_city(db, account.company_id, [data.name], None, near.state, near.district):
        fail(409, 'city_exists', f'{data.name} is already listed in {near.district or near.state}, or someone has suggested it.')
    lat, lng = (data.latitude, data.longitude) if data.latitude is not None else (near.latitude, near.longitude)
    if data.latitude is not None and distance_km(near, SimpleNamespace(latitude=lat, longitude=lng)) > NEAR_KM:
        fail(422, 'place_far', f'That point on the map is more than {NEAR_KM} km from {near.name}. Choose the town it is really in or near.')
    row = m.City(company_id=account.company_id, name=data.name.strip(), kind=data.kind, state=near.state, district=near.district,
                 parent_id=up.id if data.kind == 'area' and up else None, aliases=[], latitude=round(lat, 5), longitude=round(lng, 5), map_ref=data.map_ref,
                 is_active=False, version=1, proposed_by=account.id, proposal='pending', proposal_note=data.note)   # the note is for staff; replaced by their reason
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.city.suggested', 'reclaim_cities', row.id, None,
          {'name': row.name, 'kind': row.kind, 'near': near.name, 'note': data.note, 'from_map': data.latitude is not None, 'map_ref': data.map_ref}); db.commit()
    return c.encode({'items': suggestions_out(db, account)})


# ---------- map search for a place ----------

NEAR_KM = 60                 # a suggested place must be within this distance of the town it is said to be in or near
SAME_PLACE_KM = 15           # a map result is a listed place when that place has its name and lies this close (Redi in Sindhudurg is not Redi in Shivpuri)
AREA_TYPES = {'village', 'hamlet', 'suburb', 'neighbourhood', 'quarter', 'locality', 'isolated_dwelling', 'place_of_worship', 'temple', 'attraction', 'beach', 'fort'}
_gap = threading.Lock(); _last = [0.0]


def geocode(q: str) -> list[dict]:
    """Search OpenStreetMap (Nominatim) for a place in India. Kept to one search a second for the whole service, as its fair-use policy asks.
    Sends only the words typed, never who is searching."""
    url = get_settings().reclaim_geocoder_url
    if not url: fail(503, 'map_search_off', 'Map search is not available. Type the place in instead.')
    with _gap:
        wait = 1.0 - (time.monotonic() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.monotonic()
    try:
        r = httpx.get(url, params={'q': q, 'format': 'jsonv2', 'addressdetails': 1, 'countrycodes': 'in', 'limit': 8, 'accept-language': 'en'},
                      headers={'User-Agent': 'RECLAIM-place-search/1.0'}, timeout=8)
        r.raise_for_status(); return r.json()
    except (httpx.HTTPError, ValueError):
        fail(502, 'map_search_failed', 'The map search did not answer. Try again in a moment, or type the place in.')


@router.get('/portal/places/lookup')
def lookup_place(q: str = Query(min_length=3, max_length=100), user: User = Depends(portal), db: Session = Depends(get_db)):
    """Places on the map matching the words, each with the nearest listed city or town and whether it is listed already."""
    account = suggester(db, user)
    listed = list(db.scalars(select(m.City).where(m.City.company_id == account.company_id)))
    towns = [x for x in listed if x.is_active and x.kind in ('city', 'town') and x.latitude is not None]
    names = {}
    for x in listed:
        if x.is_active:
            for n in {x.name.lower(), *(a.lower() for a in x.aliases or [])}: names.setdefault(n, []).append(x)
    parents = {x.id: x.name for x in listed}
    items = []
    for hit in geocode(q.strip()):
        try: lat, lng = float(hit['lat']), float(hit['lon'])
        except (KeyError, TypeError, ValueError): continue
        addr = hit.get('address') or {}
        name = (hit.get('name') or hit.get('display_name', '').split(',')[0]).strip()[:120]
        if not name: continue
        point = SimpleNamespace(latitude=lat, longitude=lng)
        near = min(((t, distance_km(t, point)) for t in towns), key=lambda p: p[1], default=(None, 0))
        kind = 'town' if hit.get('addresstype') in ('town', 'city', 'municipality') else 'area'
        district = addr.get('state_district') or addr.get('county') or ''
        same = [(x, distance_km(x, point) if x.latitude is not None else (0 if district and x.district.lower() == district.lower() else 999)) for x in names.get(name.lower(), [])]
        match = min(same, key=lambda p: p[1], default=(None, 999))
        match = match[0] if match[1] <= SAME_PLACE_KM else None
        items.append({'name': name, 'kind': kind, 'type': (hit.get('addresstype') or hit.get('type') or '').replace('_', ' '),
                      'district': district, 'state': addr.get('state') or '',
                      'latitude': round(lat, 5), 'longitude': round(lng, 5), 'map_ref': f"{(hit.get('osm_type') or ' ')[0].upper()}{hit.get('osm_id') or ''}"[:40],
                      'near_id': near[0].id if near[0] and near[1] <= NEAR_KM else None, 'near': near[0].name if near[0] else '', 'near_km': round(near[1]) if near[0] else None,
                      'listed': bool(match), 'listed_id': match.id if match else None,
                      'listed_name': (f'{match.name} ({parents[match.parent_id]})' if match.parent_id in parents else match.name) if match else ''})
    return c.encode({'items': items})


# ---------- profiles ----------

class ProfileText(Input):
    about: str = Field(default='', max_length=1000)
    languages: list[str] = Field(default_factory=list, max_length=8)
    experience: str = Field(min_length=20, max_length=2000)
    qualification: str = Field(default='', max_length=2000)
    version: int

    @field_validator('about', 'experience', 'qualification')
    @classmethod
    def no_contacts(cls, value): return clean(value, 'profile')

    @field_validator('languages')
    @classmethod
    def tidy(cls, value): return list(dict.fromkeys(x.strip().title()[:30] for x in value if x.strip()))


def rating_of(db, account_id):
    avg, count = db.execute(select(func.avg(m.Review.stars), func.count(m.Review.id)).where(m.Review.provider_account_id == account_id, m.Review.hidden.is_(False))).one()
    return {'average': round(float(avg), 1) if avg else None, 'count': count}


def review_out(r, side='public'):
    out = {k: getattr(r, k) for k in ('id', 'stars', 'comment', 'reply', 'replied_at', 'created_at')}
    if side != 'public': out.update(hidden=r.hidden, hidden_note=r.hidden_note)
    return out


def profile_out(db, a):
    cities = places_with_parents(db, [*(a.city_ids or []), a.city_id])
    by_id = {str(x.id): x for x in cities}
    served = sorted((by_id[x] for x in a.city_ids or [] if x in by_id and by_id[x].is_active), key=lambda x: x.name)
    services = list(db.scalars(select(m.Service).where(m.Service.id.in_([uuid.UUID(x) for x in a.service_ids or []])).order_by(m.Service.name))) if a.service_ids else []
    done = db.scalar(select(func.count()).select_from(m.Case).join(m.Response, m.Response.id == m.Case.accepted_response_id)
                     .where(m.Response.account_id == a.id, m.Case.status == 'closed'))
    reviews = db.scalars(select(m.Review).where(m.Review.provider_account_id == a.id, m.Review.hidden.is_(False)).order_by(m.Review.created_at.desc()).limit(30))
    native = by_id.get(str(a.city_id)) if a.city_id else None
    return {'id': a.id, 'name': name_of(a), 'holder': a.holder, 'approved': a.provider_status == 'approved',
            'native_place': place_label(native, cities) if native else '', 'native_district': native.district if native else '',
            'places': [place_label(x, cities) for x in served], 'services': [x.name for x in services if x.is_active],
            'about': a.about, 'languages': a.languages or [], 'experience': a.experience, 'qualification': a.qualification,
            'qualification_checked': a.provider_status == 'approved' and a.qualification_checked_at is not None,
            'police_checked': a.provider_status == 'approved' and a.police_checked_at is not None,
            'since': a.created_at, 'jobs_completed': done, 'rating': rating_of(db, a.id), 'reviews': [review_out(r) for r in reviews],
            'has_photo': bool(db.scalar(select(m.Document.id).where(m.Document.account_id == a.id, m.Document.kind == 'selfie').limit(1)))}


def visible_provider(db, user, ident):
    """The provider, if the signed-in account may see their profile: it is their own, or the provider responded to one of their requests."""
    member, viewer = usable(db, user)
    a = db.get(m.Account, ident)
    if not a or a.company_id != viewer.company_id or a.provider_status == 'none': fail(404, 'record_not_found', 'This profile is not available to you.')
    if a.id != viewer.id:
        responded = db.scalar(select(m.Response.id).join(m.Case, m.Case.id == m.Response.case_id)
                              .where(m.Response.account_id == a.id, m.Case.account_id == viewer.id).limit(1))
        if not responded or a.provider_status != 'approved': fail(404, 'record_not_found', 'This profile is not available to you.')
    return viewer, a


@router.get('/portal/providers/{ident}')
def provider_profile(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    viewer, a = visible_provider(db, user, ident)
    return c.encode({**profile_out(db, a), 'mine': viewer.id == a.id, 'version': a.version if viewer.id == a.id else None})


@router.get('/portal/providers/{ident}/photo')
def provider_photo(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    viewer, a = visible_provider(db, user, ident)
    row = db.scalar(select(m.Document).where(m.Document.account_id == a.id, m.Document.kind == 'selfie').order_by(m.Document.created_at.desc()).limit(1))
    if not row: fail(404, 'record_not_found', 'No photo yet.')
    return Response(cipher().decrypt(row.encrypted), media_type=row.content_type, headers={'Cache-Control': 'private, max-age=3600'})


@router.put('/portal/profile')
def edit_profile(data: ProfileText, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """A provider (or applicant) updates their profile. A changed qualification is shown as not yet checked until staff look again."""
    member, a = usable(db, user, owner=True)
    if a.provider_status == 'none': fail(409, 'not_a_provider', 'Apply to offer services first.')
    c.lock(db, user); db.refresh(a, with_for_update=True); check_version(a, data.version)
    ritual = a.service_ids and set(db.scalars(select(m.Service.category).where(m.Service.id.in_([uuid.UUID(x) for x in a.service_ids])))) & set(RITUAL)
    if ritual and len(data.qualification) < 20: fail(422, 'qualification_required', 'Describe your training as a priest (at least 20 characters).')
    before = {k: getattr(a, k) for k in ('about', 'languages', 'experience', 'qualification')}
    if data.qualification != a.qualification: a.qualification_checked_at = None
    a.about, a.languages, a.experience, a.qualification = data.about, data.languages, data.experience, data.qualification
    a.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.account.profile', 'reclaim_accounts', a.id, before, data.model_dump(exclude={'version'})); db.commit()
    return provider_profile(a.id, user, db)


@router.post('/admin/accounts/{ident}/qualification-checked')
def qualification_checked(ident: uuid.UUID, request: Request, user: User = Depends(review_staff), db: Session = Depends(get_db)):
    a = company_record(db, m.Account, ident, user.company_id, lock=True)
    a.qualification_checked_at = utcnow(); a.version += 1
    audit(db, user, request.state.request_id, 'reclaim.account.qualification_checked', 'reclaim_accounts', a.id, None, {'qualification': a.qualification}); db.commit()
    return {'ok': True, 'qualification_checked_at': a.qualification_checked_at}


# ---------- reviews ----------

class ReviewInput(Input):
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default='', max_length=1000)

    @field_validator('comment')
    @classmethod
    def no_contacts(cls, value): return clean(value, 'comment')

    @model_validator(mode='after')
    def low_needs_reason(self):
        if self.stars <= 2 and len(self.comment) < 10: raise ValueError('Tell other families what went wrong (at least 10 characters).')
        return self


class ReplyInput(Input):
    reply: str = Field(min_length=5, max_length=1000)

    @field_validator('reply')
    @classmethod
    def no_contacts(cls, value): return clean(value, 'reply')


class Hide(Input):
    hidden: bool
    note: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def reason_given(self):
        if self.hidden and len(self.note.strip()) < 10: raise ValueError('Say which rule it breaks (at least 10 characters).')
        return self


def review_of(db, case_id): return db.scalar(select(m.Review).where(m.Review.case_id == case_id))


def can_review(db, case):
    return case.status == 'closed' and case.accepted_response_id is not None and case.closed_at is not None and \
        case.closed_at > utcnow() - timedelta(days=REVIEW_DAYS) and not review_of(db, case.id)


@router.post('/portal/requests/{ident}/review')
def write_review(ident: uuid.UUID, data: ReviewInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    case = db.scalar(select(m.Case).where(m.Case.id == ident, m.Case.account_id == account.id).with_for_update())
    if not case: fail(404, 'record_not_found', 'This request does not exist.')
    if review_of(db, case.id): fail(409, 'already_reviewed', 'You have already rated this work.')
    if not can_review(db, case): fail(409, 'review_closed', f'You can rate the provider once the work is completed, for {REVIEW_DAYS} days.')
    chosen = db.get(m.Response, case.accepted_response_id)
    row = m.Review(company_id=case.company_id, case_id=case.id, provider_account_id=chosen.account_id, requester_account_id=account.id, written_by=user.id,
                   stars=data.stars, comment=data.comment)
    db.add(row); db.flush()
    log(db, case, 'reviewed', f'{user.full_name} rated the work {data.stars} out of 5.', 'requester', user)
    notify.reviewed(db, case, row)
    audit(db, user, request.state.request_id, 'reclaim.review.written', 'reclaim_cases', case.id, None, {'stars': data.stars}); db.commit()
    from .cases import requester_view
    return requester_view(db, case)


@router.post('/portal/work/{ident}/review/reply')
def reply_review(ident: uuid.UUID, data: ReplyInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    row = db.scalar(select(m.Review).where(m.Review.case_id == ident, m.Review.provider_account_id == account.id).with_for_update())
    if not row: fail(404, 'record_not_found', 'There is no rating to reply to.')
    if row.reply: fail(409, 'already_replied', 'You have already replied.')
    row.reply, row.replied_at = data.reply, utcnow()
    case = db.get(m.Case, ident)
    log(db, case, 'review_reply', f'{user.full_name} replied to the rating.', 'provider', user)
    audit(db, user, request.state.request_id, 'reclaim.review.replied', 'reclaim_cases', ident); db.commit()
    from .cases import work_case
    return work_case(ident, user, db)


@router.post('/admin/reviews/{ident}')
def hide_review(ident: uuid.UUID, data: Hide, request: Request, user: User = Depends(review_staff), db: Session = Depends(get_db)):
    row = company_record(db, m.Review, ident, user.company_id, lock=True)
    before = {'hidden': row.hidden, 'note': row.hidden_note}
    row.hidden, row.hidden_note = data.hidden, data.note.strip() if data.hidden else ''
    audit(db, user, request.state.request_id, 'reclaim.review.hidden' if data.hidden else 'reclaim.review.shown', 'reclaim_reviews', row.id, before, data.model_dump()); db.commit()
    return review_out(row, 'staff')


def provider_reviews(db, account_id):
    """Every review of a provider, hidden ones included, for staff."""
    return [{**review_out(r, 'staff'), 'case_id': r.case_id, 'case_code': db.get(m.Case, r.case_id).code}
            for r in db.scalars(select(m.Review).where(m.Review.provider_account_id == account_id).order_by(m.Review.created_at.desc()))]
