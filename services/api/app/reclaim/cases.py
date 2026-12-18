"""RECLAIM cases: someone asks for a service; matching providers send a price; the requester accepts one.

- Posting is free. A case goes live at once unless a rule flags it (risky words, contact details in the public text, many cases in a day,
  a very large budget); flagged cases wait for a reviewer.
- Providers see only the public part (service, city, locality, details, date, budget). After choosing a provider the requester deposits
  the price with RECLAIM; then the requester's name, phone and exact address are released to that provider (see completion.py).
- A case is shown first to approved providers serving its place. While nobody has answered, each further response window
  (provider_response_hours) widens it by RING_KM, and at least to the next nearest place.
- Subscription services are shown only to providers with an active subscription.
- Family care requests say the kind of place, when care starts and ends, the person's age and special needs, and the attendant the family would prefer. They are shown only to providers
  whose police verification staff have checked."""
import re
import uuid
from math import cos, radians
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit, check_version, company_record
from app.sales import common as c
from app.services.access import permission_codes
from . import models as m
from .accounts import FAMILY, city_label, has_selfie, name_of, provider, subscription_required, subscription_until, usable
from . import notify
from .history import history_out, log
from .places import Place, place
from .completion import AT_WORK, job_out, payment_of
from .contact_guard import contact_in

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM cases'])
view, review, portal = (require_permission(p) for p in ('reclaim.view', 'reclaim.review', 'reclaim.portal'))
RISKY = re.compile(r'guarantee|vashikaran|black\s*magic|kala\s*ja+du|ja+du\s*-?\s*tona|tantri[kc]|love\s*problem|get\s*(?:your\s*)?(?:ex|love)\s*back|'
                   r'recovery\s*agent|threat|harass|beat\s*up|weapon|\bgun\b|drug|ganja|cash\s*pick|carry\s*cash|gold|jewel|\bloan\b|aadhaa?r|\botp\b|'
                   r'password|\bpin\b|cvv|lottery|lucky\s*number', re.I)
DAILY_LIMIT, LARGE_BUDGET = 3, Decimal('200000')
LIVE = ('open', 'in_review', 'returned', 'accepted')
IST = timezone(timedelta(hours=5, minutes=30))
PLACE_TYPES = {'home': 'Home', 'hospital': 'Hospital or clinic', 'worship': 'Temple or other place of worship', 'bank': 'Bank or post office',
               'government': 'Government office or court', 'travel': 'Railway station, bus stand or airport', 'school': 'School or college',
               'shopping': 'Market or shop', 'other': 'Somewhere else'}
NEEDS = {'wheelchair': 'Uses a wheelchair', 'walking': 'Needs help walking (stick or walker)', 'bedridden': 'Bedridden or needs lifting',
         'vision': 'Low vision or blind', 'hearing': 'Hard of hearing or deaf', 'speech': 'Speech difficulty', 'memory': 'Memory loss or dementia',
         'medical': 'Uses medical equipment (e.g. oxygen)', 'diet': 'Special diet (e.g. diabetic)'}
ATTENDANTS = {'any': 'No preference', 'female': 'A woman', 'male': 'A man'}
CARE_DAYS = 31   # longest single family care booking
RING_KM = 20   # how much further an unanswered request reaches with each response window
STATUS_TEXT = {'open': 'Open: providers can respond', 'in_review': 'Being checked by SevaSutra', 'returned': 'Returned: please change and send again',
               'rejected': 'Not accepted by SevaSutra', 'accepted': 'Provider chosen', 'delivered': 'Completed: waiting for approval', 'disputed': 'In dispute',
               'closed': 'Done', 'cancelled': 'Cancelled'}


class CaseInput(Input):
    service_id: uuid.UUID
    city_id: uuid.UUID
    title: str = Field(min_length=5, max_length=120)
    details: str = Field(min_length=20, max_length=3000)
    locality: str = Field(min_length=2, max_length=120)          # area or temple; providers see it
    address: str = Field(default='', max_length=500)              # exact place; only the chosen provider sees it
    preferred_date: date | None = None
    place_type: Literal['', 'home', 'hospital', 'worship', 'bank', 'government', 'travel', 'school', 'shopping', 'other'] = ''   # family care
    starts_at: datetime | None = None    # family care: when it starts and ends
    ends_at: datetime | None = None
    needs: list[Literal['wheelchair', 'walking', 'bedridden', 'vision', 'hearing', 'speech', 'memory', 'medical', 'diet']] = Field(default_factory=list, max_length=9)
    needs_note: str = Field(default='', max_length=500)
    person_age: int | None = Field(default=None, ge=1, le=120)    # family care: the person being cared for
    attendant: Literal['any', 'female', 'male'] = 'any'           # family care: the attendant the family would prefer
    budget: Decimal = Field(gt=0, le=10_000_000, max_digits=12, decimal_places=2)   # what the requester will pay; providers accept it or offer other terms
    location: Place | None = None      # where the requester is when posting, if they share it; only staff see it

    @model_validator(mode='after')
    def date_ahead(self):
        if self.preferred_date and self.preferred_date < date.today(): raise ValueError('Choose today or a later date')
        if self.preferred_date and self.preferred_date > date.today() + timedelta(days=365): raise ValueError('Choose a date within a year')
        return self


class CaseEdit(CaseInput):
    version: int


INCLUDED = {'materials': 'Pooja samagri or materials', 'dakshina': "Priest's dakshina", 'temple_fee': 'Temple fees', 'travel': 'Travel to the place',
            'photos': 'Photos or video, where allowed', 'prasad': 'Prasad sent to you', 'report': 'A written or photo report'}


class ResponseInput(Input):
    kind: Literal['accept', 'counter']
    price: Decimal | None = Field(default=None, gt=0, le=10_000_000, max_digits=12, decimal_places=2)
    available_on: date | None = None
    included: list[Literal['materials', 'dakshina', 'temple_fee', 'travel', 'photos', 'prasad', 'report']] = Field(default_factory=list, max_length=7)
    note: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def counter_has_terms(self):
        if self.kind == 'counter' and self.price is None: raise ValueError('Give your price')
        what = contact_in(self.note)
        if what: raise ValueError(f'The note seems to contain {what}. Contact details are exchanged when you are chosen; remove them to send.')
        return self


class Accept(Input):
    response_id: uuid.UUID
    version: int


class Review(Input):
    action: Literal['approve', 'return', 'reject']
    note: str = Field(default='', max_length=1000)
    version: int

    @model_validator(mode='after')
    def reason_given(self):
        if self.action != 'approve' and len(self.note) < 10: raise ValueError('Give the requester a reason of at least 10 characters')
        return self


# ---------- rules ----------

def flags_for(db, account, data, exclude=None):
    reasons = []
    text = f'{data.title}\n{data.details}\n{data.locality}\n{data.needs_note}'
    hit = RISKY.search(text)
    if hit: reasons.append(f'Mentions “{hit.group(0)}”, which SevaSutra checks before publishing.')
    what = contact_in(text)
    if what: reasons.append(f'The public text seems to contain {what}.')
    if exclude is None:   # counted when a request is posted; correcting it later does not count again
        today = db.scalar(select(func.count()).select_from(m.Case).where(m.Case.account_id == account.id, m.Case.created_at > utcnow() - timedelta(hours=24)))
        if today >= DAILY_LIMIT: reasons.append(f'More than {DAILY_LIMIT} requests in a day from this account.')
    if data.budget and data.budget >= LARGE_BUDGET: reasons.append('A budget of ₹2,00,000 or more.')
    return reasons


def check_choice(db, company_id, data):
    service = db.scalar(select(m.Service).where(m.Service.id == data.service_id, m.Service.company_id == company_id, m.Service.is_active))
    if not service: fail(422, 'service_unavailable', 'Choose a service SevaSutra offers.')
    if not db.scalar(select(m.City.id).where(m.City.id == data.city_id, m.City.company_id == company_id, m.City.is_active)): fail(422, 'city_not_served', 'Choose a city SevaSutra serves.')
    care_terms(service, data)
    return service


def care_terms(service, data):
    """Family care needs the kind of place and when it starts and ends; the day it starts is the request's date.
    Other services do not keep these."""
    if service.category != FAMILY:
        data.place_type, data.starts_at, data.ends_at, data.needs, data.needs_note = '', None, None, [], ''
        data.person_age, data.attendant = None, 'any'
        return
    if not data.person_age: fail(422, 'age_required', "Give the age of the person who needs care.")
    if not data.place_type: fail(422, 'place_type_required', 'Choose the kind of place: home, hospital, temple…')
    if not data.starts_at or not data.ends_at: fail(422, 'times_required', 'Give the date and time care starts and ends.')
    if not data.starts_at.tzinfo or not data.ends_at.tzinfo: fail(422, 'times_required', 'Give the times with their time zone.')
    if data.starts_at < utcnow() - timedelta(minutes=30): fail(422, 'start_past', 'Care cannot start in the past.')
    if data.starts_at > utcnow() + timedelta(days=365): fail(422, 'start_far', 'Choose a start within a year.')
    if data.ends_at <= data.starts_at: fail(422, 'end_before_start', 'Care must end after it starts.')
    if data.ends_at - data.starts_at > timedelta(days=CARE_DAYS): fail(422, 'care_too_long', f'Book at most {CARE_DAYS} days at a time; post another request for longer care.')
    what = contact_in(data.needs_note)
    if what: fail(422, 'contact_in_needs', f'Other needs seems to contain {what}. Contact details are exchanged once you choose a provider.')
    data.needs = sorted(set(data.needs), key=list(NEEDS).index)
    data.preferred_date = data.starts_at.astimezone(IST).date()


def requester(db, user):
    member, account = usable(db, user)
    if not has_selfie(db, account): fail(409, 'photo_required', 'Take your live photo first. SevaSutra checks that every account belongs to a real person.')
    if not db.scalar(select(m.Settings.is_open).where(m.Settings.company_id == account.company_id)): fail(409, 'reclaim_closed', 'SevaSutra is not taking new requests at the moment.')
    return member, account


def own_case(db, user, ident, lock=False):
    member, account = usable(db, user)
    q = select(m.Case).where(m.Case.id == ident, m.Case.account_id == account.id)
    row = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not row: fail(404, 'record_not_found', 'This request does not exist.')
    return account, row


def km_from(lat, lng):
    """SQL: straight-line km from a point to each place."""
    la, ln = func.radians(m.City.latitude), func.radians(m.City.longitude); la0, ln0 = radians(float(lat)), radians(float(lng))
    return 12742 * func.asin(func.sqrt(func.power(func.sin((la - la0) / 2), 2) + cos(la0) * func.cos(la) * func.power(func.sin((ln - ln0) / 2), 2)))


def reach_km(db, case, answered):
    """How far from the case's place it is shown: only the place itself (None) until a response window passes with no answer;
    then RING_KM more per window, and at least as far as the next nearest place per window, so a remote place still widens."""
    if answered or not case.published_at: return None
    settings = db.get(m.Settings, case.company_id)
    windows = int((utcnow() - case.published_at).total_seconds() // (3600 * max(settings.provider_response_hours, 1)))
    if windows <= 0: return None
    memo = db.info.setdefault('reclaim_reach', {})   # many providers are checked against one case in a row
    if (case.id, windows) not in memo:
        home = db.get(m.City, case.city_id); d = km_from(home.latitude, home.longitude)
        kth = db.scalar(select(d).where(m.City.company_id == case.company_id, m.City.is_active, m.City.id != home.id).order_by(d).offset(windows - 1).limit(1))
        memo[(case.id, windows)] = max(RING_KM * windows, float(kth or 0))
    return memo[(case.id, windows)]


def reaches(db, case, answered, city_ids):
    """Whether a provider serving these places may see the case now. Serving a town covers its areas and temples."""
    ids = {uuid.UUID(x) if isinstance(x, str) else x for x in city_ids or []}
    if case.city_id in ids: return True
    home = db.get(m.City, case.city_id)
    if home.parent_id and home.parent_id in ids: return True
    radius = reach_km(db, case, answered)
    if radius is None or not ids: return False
    d = km_from(home.latitude, home.longitude)
    return bool(db.scalar(select(func.count()).select_from(m.City).where(m.City.id.in_(ids), m.City.is_active, d <= radius + 0.5)))


def live_responses(db, case_id):
    return db.scalar(select(func.count()).select_from(m.Response).where(m.Response.case_id == case_id, m.Response.status.in_(('sent', 'accepted'))))


def can_see(db, account, case, service=None):
    """Whether this approved provider may see (and answer) this open case."""
    service = service or db.get(m.Service, case.service_id)
    if case.account_id == account.id or str(case.service_id) not in (account.service_ids or []): return False
    if service.category == FAMILY and not account.police_checked_at: return False   # staff check the police verification first
    if service.model == 'subscription' and subscription_required(db, account.company_id) and not subscription_until(db, account.id): return False
    return reaches(db, case, live_responses(db, case.id) > 0, account.city_ids)


def contacts_released(db, case, service):
    """Requester and provider details are exchanged once the requester has deposited the agreed price with RECLAIM."""
    return case.status in AT_WORK and payment_of(db, case.id) is not None


def public_case(db, case, service=None):
    service = service or db.get(m.Service, case.service_id)
    return {'id': case.id, 'code': case.code, 'status': case.status, 'status_text': STATUS_TEXT[case.status], 'service': service.name, 'service_id': service.id,
            'category': service.category, 'model': service.model, 'city': place_name(db, case.city_id), 'city_id': case.city_id, 'title': case.title,
            'details': case.details, 'locality': case.locality, 'preferred_date': case.preferred_date, 'budget': case.budget,
            'place_type': case.place_type, 'place_type_text': PLACE_TYPES.get(case.place_type, ''), 'starts_at': case.starts_at, 'ends_at': case.ends_at,
            'needs': case.needs or [], 'needs_text': [NEEDS[x] for x in case.needs or [] if x in NEEDS], 'needs_note': case.needs_note,
            'person_age': case.person_age, 'attendant': case.attendant, 'attendant_text': ATTENDANTS.get(case.attendant, ''),
            'published_at': case.published_at, 'created_at': case.created_at}


def place_name(db, place_id):
    """Redi (Vengurla) for an area, the name alone for a city or town."""
    x = db.get(m.City, place_id)
    up = db.get(m.City, x.parent_id) if x.parent_id else None
    return f'{x.name} ({up.name})' if up else x.name


def response_out(db, r, contacts=False):
    p = db.get(m.Account, r.account_id)
    from .profiles import rating_of
    out = {'id': r.id, 'provider': name_of(p), 'provider_id': p.id, 'rating': rating_of(db, p.id), 'provider_city': city_label(db, p), 'price': r.price, 'kind': r.kind, 'note': r.message,
           'included': [INCLUDED[x] for x in r.included or [] if x in INCLUDED],
           'available_on': r.available_on, 'status': r.status, 'created_at': r.created_at}
    if contacts: out['contact'] = {'name': p.contact_name, 'phone': p.phone, 'email': p.email}
    return out


def requester_view(db, case):
    service = db.get(m.Service, case.service_id); released = contacts_released(db, case, service)
    responses = db.scalars(select(m.Response).where(m.Response.case_id == case.id, m.Response.status != 'withdrawn').order_by(m.Response.price, m.Response.created_at))
    return c.encode({**public_case(db, case, service), 'address': case.address, 'contact_phone': case.contact_phone, 'flags': case.flags,
                     'review_note': case.review_note, 'version': case.version, 'job': job_out(db, case, 'requester'), 'history': history_out(db, case, 'requester'),
                     'payment_pending': case.status == 'accepted' and not payment_of(db, case.id),
                     'review': review_for(db, case, 'requester'), 'can_review': can_review(db, case), 'can_cancel': case.status in CANCELLABLE, 'can_remove': case.status in REMOVABLE and not case.removed_at,
                     'responses': [response_out(db, r, released and r.id == case.accepted_response_id) for r in responses]})


def review_for(db, case, side):
    from .profiles import review_of, review_out
    r = review_of(db, case.id)
    return review_out(r, side) if r else None


def can_review(db, case):
    from .profiles import can_review as allowed
    return allowed(db, case)


def code_for(db, company_id):
    return f'RQ-{db.scalar(select(func.count()).select_from(m.Case).where(m.Case.company_id == company_id)) + 1:05d}'


# ---------- requesters ----------

@router.get('/portal/requests')
def my_requests(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    rows = list(db.scalars(select(m.Case).where(m.Case.account_id == account.id, m.Case.removed_at.is_(None)).order_by(m.Case.created_at.desc()).limit(100)))
    count = lambda statuses: dict(db.execute(select(m.Response.case_id, func.count()).where(m.Response.case_id.in_([r.id for r in rows]), m.Response.status.in_(statuses))
                                           .group_by(m.Response.case_id)).all()) if rows else {}
    live, waiting = count(('sent', 'accepted')), count(('sent',))
    # waiting: responses the requester can still choose from (an open request only)
    return c.encode({'items': [{**public_case(db, r), 'responses': live.get(r.id, 0), 'waiting': waiting.get(r.id, 0) if r.status == 'open' else 0} for r in rows]})


@router.post('/portal/requests')
def post_request(data: CaseInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = requester(db, user)
    c.lock(db, user); check_choice(db, account.company_id, data)
    reasons = flags_for(db, account, data)
    row = m.Case(company_id=account.company_id, code=code_for(db, account.company_id), account_id=account.id, created_by=user.id, flags=reasons,
                 status='in_review' if reasons else 'open', published_at=None if reasons else utcnow(), review_note='', version=1,
                 submitted_at_place=place(data.location), contact_phone=member.phone or account.phone,   # the number given at registration
                 **data.model_dump(exclude={'location'}))
    db.add(row); db.flush()
    log(db, row, 'posted', f'Request posted by {user.full_name}.', 'requester', user)
    log(db, row, 'checking' if reasons else 'published', 'SevaSutra is checking the request before publishing it.' if reasons else 'Published: matching providers can respond.')
    if row.status == 'open': notify.new_request(db, row)
    audit(db, user, request.state.request_id, 'reclaim.case.posted', 'reclaim_cases', row.id, None, {'status': row.status, 'flags': reasons})
    db.commit()
    return requester_view(db, row)


@router.get('/portal/requests/{ident}')
def my_request(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    row = own_case(db, user, ident)[1]
    if row.status == 'closed' and not row.completion_seen_at:   # Home stops showing it once the requester has looked
        row.completion_seen_at = utcnow(); db.commit()
    return requester_view(db, row)


@router.put('/portal/requests/{ident}')
def edit_request(ident: uuid.UUID, data: CaseEdit, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Change a request that is being checked or was returned, or an open one nobody has answered yet. The rules run again."""
    account, row = own_case(db, user, ident, lock=True); check_version(row, data.version)
    if row.status not in ('in_review', 'returned', 'open') or (row.status == 'open' and live_responses(db, row.id)):
        fail(409, 'case_locked', 'This request can no longer be changed. Cancel it and post a new one.')
    check_choice(db, account.company_id, data)
    reasons = flags_for(db, account, data, exclude=row.id)
    for key, value in data.model_dump(exclude={'version', 'location'}).items(): setattr(row, key, value)
    row.flags, row.status, row.review_note = reasons, 'in_review' if reasons else 'open', ''
    row.published_at = None if reasons else (row.published_at or utcnow())
    row.version += 1; db.flush()
    log(db, row, 'changed', f'Request changed by {user.full_name}' + ('; SevaSutra is checking it again.' if reasons else '.'), 'requester', user)
    if row.status == 'open': notify.new_request(db, row)   # providers already told are not told again
    audit(db, user, request.state.request_id, 'reclaim.case.changed', 'reclaim_cases', row.id, None, {'status': row.status, 'flags': reasons})
    db.commit()
    return requester_view(db, row)


CANCELLABLE = ('open', 'in_review', 'returned')     # once a provider is chosen the request is a commitment and cannot be cancelled
REMOVABLE = ('cancelled', 'rejected')


@router.post('/portal/requests/{ident}/cancel')
def cancel_request(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, row = own_case(db, user, ident, lock=True)
    if row.status not in CANCELLABLE: fail(409, 'case_locked', 'A request cannot be cancelled once you have chosen a provider. If something is wrong, raise it with SevaSutra.')
    row.status, row.closed_at = 'cancelled', utcnow(); row.version += 1
    for r in db.scalars(select(m.Response).where(m.Response.case_id == row.id, m.Response.status == 'sent')): r.status = 'declined'
    log(db, row, 'cancelled', f'Request cancelled by {user.full_name}.', 'requester', user)
    audit(db, user, request.state.request_id, 'reclaim.case.cancelled', 'reclaim_cases', row.id); db.commit()
    return requester_view(db, row)


@router.post('/portal/requests/{ident}/remove')
def remove_request(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Takes a cancelled or rejected request off the requester's list. The record and its history stay for RECLAIM."""
    account, row = own_case(db, user, ident, lock=True)
    if row.status not in REMOVABLE: fail(409, 'case_not_removable', 'Only a cancelled request can be removed from your list.')
    if not row.removed_at:
        row.removed_at = utcnow(); row.version += 1
        log(db, row, 'removed', f'Removed from the list by {user.full_name}.', 'requester', user, seen_by=('requester',))
        audit(db, user, request.state.request_id, 'reclaim.case.removed', 'reclaim_cases', row.id); db.commit()
    return {'ok': True}


@router.post('/portal/requests/{ident}/accept')
def accept(ident: uuid.UUID, data: Accept, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, row = own_case(db, user, ident, lock=True); check_version(row, data.version)
    if row.status != 'open': fail(409, 'case_locked', 'A provider can be chosen only for an open request.')
    chosen = db.scalar(select(m.Response).where(m.Response.id == data.response_id, m.Response.case_id == row.id, m.Response.status == 'sent').with_for_update())
    if not chosen: fail(404, 'record_not_found', 'This response is no longer available.')
    p = db.get(m.Account, chosen.account_id)
    if p.status != 'active' or p.provider_status != 'approved': fail(409, 'provider_unavailable', 'This provider can no longer take work. Choose another response.')
    declined = list(db.scalars(select(m.Response).where(m.Response.case_id == row.id, m.Response.status == 'sent', m.Response.id != chosen.id)))
    for r in declined: r.status = 'declined'
    chosen.status = 'accepted'; row.status, row.accepted_response_id = 'accepted', chosen.id; row.version += 1
    log(db, row, 'chosen', f'{name_of(p)} chosen at ₹{chosen.price:,.2f} by {user.full_name}. Waiting for the requester to deposit the payment with SevaSutra.', 'requester', user)
    for r in declined: log(db, row, 'not_chosen', 'Another provider was chosen.', seen_by=('provider',), provider_account_id=r.account_id)
    notify.chosen(db, row, chosen, declined)
    audit(db, user, request.state.request_id, 'reclaim.case.accepted', 'reclaim_cases', row.id, None,
          {'response': chosen.id, 'provider': name_of(p), 'price': chosen.price})
    db.commit()
    return requester_view(db, row)


# ---------- providers ----------

@router.get('/portal/work')
def work(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = provider(db, user)
    services = {s.id: s for s in db.scalars(select(m.Service).where(m.Service.id.in_([uuid.UUID(x) for x in account.service_ids or []])))}
    mine = {r.case_id: r for r in db.scalars(select(m.Response).where(m.Response.account_id == account.id))}
    candidates = db.scalars(select(m.Case).where(m.Case.company_id == account.company_id, m.Case.status == 'open', m.Case.service_id.in_(list(services)))
                            .order_by(m.Case.published_at.desc()).limit(300))
    open_cases = [public_case(db, x, services[x.service_id]) for x in candidates if x.id not in mine and can_see(db, account, x, services[x.service_id])]
    answered = [{**public_case(db, db.get(m.Case, r.case_id)), 'my_response': response_out(db, r)} for r in sorted(mine.values(), key=lambda r: r.created_at, reverse=True)[:100]]
    needs = any(s.model == 'subscription' for s in services.values()) and subscription_required(db, account.company_id)
    return c.encode({'open': open_cases, 'answered': answered, 'subscription': {'needed': needs, 'until': subscription_until(db, account.id),
                     'fee': db.get(m.Settings, account.company_id).subscription_fee}})


def provider_case(db, user, ident, lock=False):
    member, account = provider(db, user)
    q = select(m.Case).where(m.Case.id == ident, m.Case.company_id == account.company_id)
    case = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    mine = case and db.scalar(select(m.Response).where(m.Response.case_id == case.id, m.Response.account_id == account.id).order_by(m.Response.created_at.desc()))
    if not case or not (mine or (case.status == 'open' and can_see(db, account, case))): fail(404, 'record_not_found', 'This request is not available to you.')
    return account, case, mine


@router.get('/portal/work/{ident}')
def work_case(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, mine = provider_case(db, user, ident)
    service = db.get(m.Service, case.service_id); out = public_case(db, case, service)
    if case.status != 'open' and not (mine and mine.status == 'accepted'): out.update(details='', budget=None)   # someone else's job now
    out['my_response'] = response_out(db, mine) if mine else None
    if mine and mine.status == 'accepted' and contacts_released(db, case, service):
        req = db.get(m.Account, case.account_id)
        out['requester'] = {'name': req.contact_name, 'phone': case.contact_phone, 'address': case.address}
    out['payment_pending'] = bool(mine and mine.status == 'accepted' and case.status == 'accepted' and not payment_of(db, case.id))
    out['job'] = job_out(db, case, 'provider') if mine and mine.status == 'accepted' else None
    out['included_options'] = INCLUDED
    out['history'] = history_out(db, case, 'provider', account.id) if mine else []
    mine_chosen = bool(mine and mine.status == 'accepted')
    out['review'] = review_for(db, case, 'provider') if mine_chosen else None
    out['can_reply'] = bool(mine_chosen and out['review'] and not out['review']['reply'])
    return c.encode(out)


@router.post('/portal/work/{ident}/responses')
def respond(ident: uuid.UUID, data: ResponseInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, mine = provider_case(db, user, ident, lock=True)
    if case.status != 'open': fail(409, 'case_closed', 'This request is no longer open.')
    if mine and mine.status in ('sent', 'accepted'): fail(409, 'already_responded', 'You have already responded. Withdraw it first to send a new one.')
    if data.kind == 'accept':
        if not case.budget: fail(409, 'no_budget', 'This request has no budget to accept. Offer your terms instead.')
        price, day, included, note = case.budget, case.preferred_date, [], ''
    else:
        price, day, included, note = data.price, data.available_on, sorted(set(data.included)), data.note.strip()
        if day and day < date.today(): fail(422, 'date_past', 'Choose today or a later date.')
        if price == case.budget and day == case.preferred_date and not included and not note: fail(422, 'same_terms', 'These are the terms as posted. Accept the request instead.')
    row = m.Response(company_id=case.company_id, case_id=case.id, account_id=account.id, user_id=user.id, status='sent', version=1,
                     kind=data.kind, price=price, available_on=day, included=included, message=note)
    db.add(row); db.flush()
    terms = 'accepted the request as posted' if data.kind == 'accept' else f'offered ₹{price:,.2f}' + (f' for {day:%d %b %Y}' if day else '')
    log(db, case, 'response', f'{name_of(account)} {terms} ({user.full_name}).', 'provider', user, provider_account_id=account.id)
    notify.response(db, case, row)
    audit(db, user, request.state.request_id, 'reclaim.response.sent', 'reclaim_cases', case.id, None, {'provider': name_of(account), 'price': row.price})
    db.commit()
    return work_case(case.id, user, db)


@router.post('/portal/work/{ident}/withdraw')
def withdraw(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, mine = provider_case(db, user, ident, lock=True)
    if not mine or mine.status != 'sent': fail(409, 'nothing_to_withdraw', 'Only a response that is still waiting can be withdrawn.')
    mine.status = 'withdrawn'; mine.version += 1
    log(db, case, 'withdrawn', f'{name_of(account)} withdrew their response.', 'provider', user, provider_account_id=account.id)
    audit(db, user, request.state.request_id, 'reclaim.response.withdrawn', 'reclaim_cases', case.id, None, {'provider': name_of(account)}); db.commit()
    return work_case(case.id, user, db)


# ---------- staff ----------

@router.get('/admin/cases')
def cases(status: str = Query(default='in_review', pattern='^(open|in_review|returned|rejected|accepted|delivered|disputed|closed|cancelled|all)$'), q: str = Query(default='', max_length=100),
          page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    mine = m.Case.company_id == user.company_id
    counts = dict(db.execute(select(m.Case.status, func.count()).where(mine).group_by(m.Case.status)).all())
    base = select(m.Case).where(mine, *(() if status == 'all' else (m.Case.status == status,)))
    if q: base = base.where(m.Case.code.icontains(q, autoescape=True) | m.Case.title.icontains(q, autoescape=True))
    rows = db.scalars(base.order_by(m.Case.created_at.desc()).offset((page - 1) * 25).limit(25))
    return c.encode({'items': [{**public_case(db, r), 'flags': r.flags, 'requester': name_of(db.get(m.Account, r.account_id))} for r in rows],
                     'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 25, 'counts': counts})


@router.get('/admin/cases/{ident}')
def case(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id)
    req = db.get(m.Account, row.account_id)
    from .places import staff_places
    return c.encode({**requester_view(db, row), 'requester': {'id': req.id, 'code': req.code, 'name': name_of(req)}, 'job': job_out(db, row, 'staff'),
                     'history': history_out(db, row, 'staff'), 'places': staff_places(db, row), 'can_review': 'reclaim.review' in permission_codes(user)})


@router.post('/admin/cases/{ident}/decision')
def decide_case(ident: uuid.UUID, data: Review, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    c.lock(db, user)
    row = company_record(db, m.Case, ident, user.company_id, lock=True); check_version(row, data.version)
    if row.status != 'in_review': fail(409, 'invalid_status', 'Only a request waiting for review can be decided.')
    row.status = {'approve': 'open', 'return': 'returned', 'reject': 'rejected'}[data.action]
    row.review_note, row.reviewed_by = data.note, user.id
    if data.action == 'approve': row.published_at = utcnow()
    row.version += 1; db.flush()
    log(db, row, f'review_{data.action}', {'approve': 'SevaSutra checked and published the request.', 'return': f'SevaSutra returned the request: {data.note}',
                                           'reject': f'SevaSutra did not accept the request: {data.note}'}[data.action], 'staff', user, seen_by=('requester',))
    if row.status == 'open': notify.new_request(db, row)
    audit(db, user, request.state.request_id, f'reclaim.case.decision.{data.action}', 'reclaim_cases', row.id, None, {'note': data.note}); db.commit()
    return case(row.id, user, db)
