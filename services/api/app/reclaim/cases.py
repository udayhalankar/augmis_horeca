"""RECLAIM cases: someone asks for a service; matching providers send a price; the requester accepts one.

- Posting is free. A case goes live at once unless a rule flags it (risky words, contact details in the public text, many cases in a day,
  a very large budget); flagged cases wait for a reviewer.
- Providers see only the public part (service, city, locality, details, date, budget). The requester's name, phone and exact address
  are released to the accepted provider: at acceptance for subscription services, after secured payment for commission services (stage 4).
- A case is shown first to approved providers working in its city. While nobody has answered, each further response window
  (provider_response_hours) adds the next nearest city.
- Subscription services are shown only to providers with an active subscription."""
import re
import uuid
from datetime import date, timedelta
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
from .accounts import mobile, name_of, provider, subscription_until, usable
from .service import nearest

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM cases'])
view, review, portal = (require_permission(p) for p in ('reclaim.view', 'reclaim.review', 'reclaim.portal'))
RISKY = re.compile(r'guarantee|vashikaran|black\s*magic|kala\s*ja+du|ja+du\s*-?\s*tona|tantri[kc]|love\s*problem|get\s*(?:your\s*)?(?:ex|love)\s*back|'
                   r'recovery\s*agent|threat|harass|beat\s*up|weapon|\bgun\b|drug|ganja|cash\s*pick|carry\s*cash|gold|jewel|\bloan\b|aadhaa?r|\botp\b|'
                   r'password|\bpin\b|cvv|lottery|lucky\s*number', re.I)
CONTACT = re.compile(r'(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|[\w.+-]+@[\w-]+\.[\w.]+|https?://|www\.', re.I)
DAILY_LIMIT, LARGE_BUDGET = 3, Decimal('200000')
LIVE = ('open', 'in_review', 'returned', 'accepted')
STATUS_TEXT = {'open': 'Open: providers can respond', 'in_review': 'Being checked by RECLAIM', 'returned': 'Returned: please change and send again',
               'rejected': 'Not accepted by RECLAIM', 'accepted': 'Provider chosen', 'closed': 'Done', 'cancelled': 'Cancelled'}


class CaseInput(Input):
    service_id: uuid.UUID
    city_id: uuid.UUID
    title: str = Field(min_length=5, max_length=120)
    details: str = Field(min_length=20, max_length=3000)
    locality: str = Field(min_length=2, max_length=120)          # area or temple; providers see it
    address: str = Field(default='', max_length=500)              # exact place; only the chosen provider sees it
    contact_phone: str = Field(min_length=10, max_length=16)
    preferred_date: date | None = None
    budget: Decimal | None = Field(default=None, ge=0, le=10_000_000, max_digits=12, decimal_places=2)

    @field_validator('contact_phone')
    @classmethod
    def phone_ok(cls, value): return mobile(value)

    @model_validator(mode='after')
    def date_ahead(self):
        if self.preferred_date and self.preferred_date < date.today(): raise ValueError('Choose today or a later date')
        if self.preferred_date and self.preferred_date > date.today() + timedelta(days=365): raise ValueError('Choose a date within a year')
        return self


class CaseEdit(CaseInput):
    version: int


class ResponseInput(Input):
    price: Decimal = Field(ge=0, le=10_000_000, max_digits=12, decimal_places=2)
    message: str = Field(min_length=10, max_length=1500)
    available_on: date | None = None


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
    text = f'{data.title}\n{data.details}\n{data.locality}'
    hit = RISKY.search(text)
    if hit: reasons.append(f'Mentions “{hit.group(0)}”, which RECLAIM checks before publishing.')
    if CONTACT.search(text): reasons.append('Has a phone number, email or link in the public text.')
    if exclude is None:   # counted when a request is posted; correcting it later does not count again
        today = db.scalar(select(func.count()).select_from(m.Case).where(m.Case.account_id == account.id, m.Case.created_at > utcnow() - timedelta(hours=24)))
        if today >= DAILY_LIMIT: reasons.append(f'More than {DAILY_LIMIT} requests in a day from this account.')
    if data.budget and data.budget >= LARGE_BUDGET: reasons.append('A budget of ₹2,00,000 or more.')
    return reasons


def check_choice(db, company_id, data):
    service = db.scalar(select(m.Service).where(m.Service.id == data.service_id, m.Service.company_id == company_id, m.Service.is_active))
    if not service: fail(422, 'service_unavailable', 'Choose a service RECLAIM offers.')
    if not db.scalar(select(m.City.id).where(m.City.id == data.city_id, m.City.company_id == company_id, m.City.is_active)): fail(422, 'city_not_served', 'Choose a city RECLAIM serves.')
    return service


def requester(db, user):
    member, account = usable(db, user)
    if not db.scalar(select(m.Settings.is_open).where(m.Settings.company_id == account.company_id)): fail(409, 'reclaim_closed', 'RECLAIM is not taking new requests at the moment.')
    return member, account


def own_case(db, user, ident, lock=False):
    member, account = usable(db, user)
    q = select(m.Case).where(m.Case.id == ident, m.Case.account_id == account.id)
    row = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not row: fail(404, 'record_not_found', 'This request does not exist.')
    return account, row


def visible_cities(db, case, answered):
    """The case's city, then one more nearest city per response window that passes with no answer."""
    if answered or not case.published_at: return {case.city_id}
    settings = db.get(m.Settings, case.company_id)
    windows = int((utcnow() - case.published_at).total_seconds() // (3600 * max(settings.provider_response_hours, 1)))
    if windows <= 0: return {case.city_id}
    cities = list(db.scalars(select(m.City).where(m.City.company_id == case.company_id)))
    home = next(x for x in cities if x.id == case.city_id)
    return {case.city_id, *(x.id for x, _ in nearest(home, cities)[:windows])}


def live_responses(db, case_id):
    return db.scalar(select(func.count()).select_from(m.Response).where(m.Response.case_id == case_id, m.Response.status.in_(('sent', 'accepted'))))


def can_see(db, account, case, service=None):
    """Whether this approved provider may see (and answer) this open case."""
    service = service or db.get(m.Service, case.service_id)
    if case.account_id == account.id or str(case.service_id) not in (account.service_ids or []): return False
    if service.model == 'subscription' and not subscription_until(db, account.id): return False
    return bool(visible_cities(db, case, live_responses(db, case.id) > 0) & {uuid.UUID(x) for x in account.city_ids or []})


def contacts_released(case, service):
    """Requester and provider details are exchanged once a provider is chosen: at once for subscription services,
    after secured payment for commission services (stage 4)."""
    return case.status in ('accepted', 'closed') and service.model == 'subscription'


def public_case(db, case, service=None):
    service = service or db.get(m.Service, case.service_id)
    return {'id': case.id, 'code': case.code, 'status': case.status, 'status_text': STATUS_TEXT[case.status], 'service': service.name, 'service_id': service.id,
            'category': service.category, 'model': service.model, 'city': db.get(m.City, case.city_id).name, 'city_id': case.city_id, 'title': case.title,
            'details': case.details, 'locality': case.locality, 'preferred_date': case.preferred_date, 'budget': case.budget,
            'published_at': case.published_at, 'created_at': case.created_at}


def response_out(db, r, contacts=False):
    p = db.get(m.Account, r.account_id)
    out = {'id': r.id, 'provider': name_of(p), 'provider_city': db.get(m.City, p.city_id).name, 'price': r.price, 'message': r.message,
           'available_on': r.available_on, 'status': r.status, 'created_at': r.created_at}
    if contacts: out['contact'] = {'name': p.contact_name, 'phone': p.phone, 'email': p.email}
    return out


def requester_view(db, case):
    service = db.get(m.Service, case.service_id); released = contacts_released(case, service)
    responses = db.scalars(select(m.Response).where(m.Response.case_id == case.id, m.Response.status != 'withdrawn').order_by(m.Response.price, m.Response.created_at))
    return c.encode({**public_case(db, case, service), 'address': case.address, 'contact_phone': case.contact_phone, 'flags': case.flags,
                     'review_note': case.review_note, 'version': case.version, 'payment_pending': case.status == 'accepted' and service.model == 'commission',
                     'responses': [response_out(db, r, released and r.id == case.accepted_response_id) for r in responses]})


def code_for(db, company_id):
    return f'RQ-{db.scalar(select(func.count()).select_from(m.Case).where(m.Case.company_id == company_id)) + 1:05d}'


# ---------- requesters ----------

@router.get('/portal/requests')
def my_requests(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    rows = list(db.scalars(select(m.Case).where(m.Case.account_id == account.id).order_by(m.Case.created_at.desc()).limit(100)))
    counts = dict(db.execute(select(m.Response.case_id, func.count()).where(m.Response.case_id.in_([r.id for r in rows]), m.Response.status.in_(('sent', 'accepted')))
                             .group_by(m.Response.case_id)).all()) if rows else {}
    return c.encode({'items': [{**public_case(db, r), 'responses': counts.get(r.id, 0)} for r in rows]})


@router.post('/portal/requests')
def post_request(data: CaseInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = requester(db, user)
    c.lock(db, user); check_choice(db, account.company_id, data)
    reasons = flags_for(db, account, data)
    row = m.Case(company_id=account.company_id, code=code_for(db, account.company_id), account_id=account.id, created_by=user.id, flags=reasons,
                 status='in_review' if reasons else 'open', published_at=None if reasons else utcnow(), review_note='', version=1, **data.model_dump())
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.case.posted', 'reclaim_cases', row.id, None, {'status': row.status, 'flags': reasons})
    db.commit()
    return requester_view(db, row)


@router.get('/portal/requests/{ident}')
def my_request(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    return requester_view(db, own_case(db, user, ident)[1])


@router.put('/portal/requests/{ident}')
def edit_request(ident: uuid.UUID, data: CaseEdit, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Change a request that is being checked or was returned, or an open one nobody has answered yet. The rules run again."""
    account, row = own_case(db, user, ident, lock=True); check_version(row, data.version)
    if row.status not in ('in_review', 'returned', 'open') or (row.status == 'open' and live_responses(db, row.id)):
        fail(409, 'case_locked', 'This request can no longer be changed. Cancel it and post a new one.')
    check_choice(db, account.company_id, data)
    reasons = flags_for(db, account, data, exclude=row.id)
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(row, key, value)
    row.flags, row.status, row.review_note = reasons, 'in_review' if reasons else 'open', ''
    row.published_at = None if reasons else (row.published_at or utcnow())
    row.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.case.changed', 'reclaim_cases', row.id, None, {'status': row.status, 'flags': reasons})
    db.commit()
    return requester_view(db, row)


@router.post('/portal/requests/{ident}/cancel')
def cancel_request(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, row = own_case(db, user, ident, lock=True)
    if row.status not in ('open', 'in_review', 'returned'): fail(409, 'case_locked', 'Only a request without a chosen provider can be cancelled.')
    row.status, row.closed_at = 'cancelled', utcnow(); row.version += 1
    for r in db.scalars(select(m.Response).where(m.Response.case_id == row.id, m.Response.status == 'sent')): r.status = 'declined'
    audit(db, user, request.state.request_id, 'reclaim.case.cancelled', 'reclaim_cases', row.id); db.commit()
    return requester_view(db, row)


@router.post('/portal/requests/{ident}/accept')
def accept(ident: uuid.UUID, data: Accept, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, row = own_case(db, user, ident, lock=True); check_version(row, data.version)
    if row.status != 'open': fail(409, 'case_locked', 'A provider can be chosen only for an open request.')
    chosen = db.scalar(select(m.Response).where(m.Response.id == data.response_id, m.Response.case_id == row.id, m.Response.status == 'sent').with_for_update())
    if not chosen: fail(404, 'record_not_found', 'This response is no longer available.')
    p = db.get(m.Account, chosen.account_id)
    if p.status != 'active' or p.provider_status != 'approved': fail(409, 'provider_unavailable', 'This provider can no longer take work. Choose another response.')
    for r in db.scalars(select(m.Response).where(m.Response.case_id == row.id, m.Response.status == 'sent')): r.status = 'declined'
    chosen.status = 'accepted'; row.status, row.accepted_response_id = 'accepted', chosen.id; row.version += 1
    audit(db, user, request.state.request_id, 'reclaim.case.accepted', 'reclaim_cases', row.id, None, {'response': chosen.id, 'provider': name_of(p), 'price': chosen.price})
    db.commit()
    return requester_view(db, row)


@router.post('/portal/requests/{ident}/close')
def close_request(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """The requester confirms the service was done."""
    account, row = own_case(db, user, ident, lock=True)
    if row.status != 'accepted' or db.get(m.Service, row.service_id).model != 'subscription':
        fail(409, 'case_locked', 'Only an accepted request for a subscription service is closed this way. Paid services close after payment.')
    row.status, row.closed_at = 'closed', utcnow(); row.version += 1
    audit(db, user, request.state.request_id, 'reclaim.case.closed', 'reclaim_cases', row.id); db.commit()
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
    needs = any(s.model == 'subscription' for s in services.values())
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
    if mine and mine.status == 'accepted' and contacts_released(case, service):
        req = db.get(m.Account, case.account_id)
        out['requester'] = {'name': req.contact_name, 'phone': case.contact_phone, 'address': case.address}
    out['payment_pending'] = bool(mine and mine.status == 'accepted' and service.model == 'commission')
    return c.encode(out)


@router.post('/portal/work/{ident}/responses')
def respond(ident: uuid.UUID, data: ResponseInput, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, mine = provider_case(db, user, ident, lock=True)
    if case.status != 'open': fail(409, 'case_closed', 'This request is no longer open.')
    if mine and mine.status in ('sent', 'accepted'): fail(409, 'already_responded', 'You have already responded. Withdraw it first to send a new one.')
    if data.available_on and data.available_on < date.today(): fail(422, 'date_past', 'Choose today or a later date.')
    row = m.Response(company_id=case.company_id, case_id=case.id, account_id=account.id, user_id=user.id, status='sent', version=1, **data.model_dump())
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.response.sent', 'reclaim_cases', case.id, None, {'provider': name_of(account), 'price': row.price})
    db.commit()
    return work_case(case.id, user, db)


@router.post('/portal/work/{ident}/withdraw')
def withdraw(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, mine = provider_case(db, user, ident, lock=True)
    if not mine or mine.status != 'sent': fail(409, 'nothing_to_withdraw', 'Only a response that is still waiting can be withdrawn.')
    mine.status = 'withdrawn'; mine.version += 1
    audit(db, user, request.state.request_id, 'reclaim.response.withdrawn', 'reclaim_cases', case.id, None, {'provider': name_of(account)}); db.commit()
    return work_case(case.id, user, db)


# ---------- staff ----------

@router.get('/admin/cases')
def cases(status: str = Query(default='in_review', pattern='^(open|in_review|returned|rejected|accepted|closed|cancelled|all)$'), q: str = Query(default='', max_length=100),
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
    return c.encode({**requester_view(db, row), 'requester': {'id': req.id, 'code': req.code, 'name': name_of(req)}, 'can_review': 'reclaim.review' in permission_codes(user)})


@router.post('/admin/cases/{ident}/decision')
def decide_case(ident: uuid.UUID, data: Review, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    c.lock(db, user)
    row = company_record(db, m.Case, ident, user.company_id, lock=True); check_version(row, data.version)
    if row.status != 'in_review': fail(409, 'invalid_status', 'Only a request waiting for review can be decided.')
    row.status = {'approve': 'open', 'return': 'returned', 'reject': 'rejected'}[data.action]
    row.review_note, row.reviewed_by = data.note, user.id
    if data.action == 'approve': row.published_at = utcnow()
    row.version += 1
    audit(db, user, request.state.request_id, f'reclaim.case.decision.{data.action}', 'reclaim_cases', row.id, None, {'note': data.note}); db.commit()
    return case(row.id, user, db)
