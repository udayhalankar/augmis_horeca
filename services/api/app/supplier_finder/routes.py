"""Supplier finder API: searches, leads (with evidence), review, one invitation per supplier, and opt-outs."""
import re
import secrets
import uuid
from email.message import EmailMessage
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import Company, User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.sales import common as c
from . import facts, models as m
from .service import domain_of, opted_out

router = APIRouter(prefix='/api/v1/supplier-finder', tags=['Supplier finder'],
                   dependencies=[Depends(require_permission('bi.access'))])  # AI agents: Business Intelligence, administrators only
public = APIRouter(prefix='/api/v1/public/supplier-invites', tags=['Supplier finder'])
view = require_permission('onboarding.view')
manage = require_permission('onboarding.manage')


class SearchInput(Input):
    categories: list[str] = Field(min_length=1, max_length=8)
    area: str = Field(min_length=2, max_length=160)
    keywords: str = Field(default='', max_length=300)
    max_leads: int = Field(default=15, ge=1, le=50)

    @field_validator('categories')
    @classmethod
    def _cats(cls, v):
        out = [x.strip()[:80] for x in v if x.strip()]
        if not out: raise ValueError('Enter at least one category')
        return out


class ReviewInput(Input):
    status: Literal['new', 'approved', 'rejected']
    note: str = Field(default='', max_length=500)


class PersonInput(Input):
    name: str = Field(min_length=2, max_length=120)
    designation: str = Field(default='', max_length=120)


class LeadEdit(Input):
    """Corrections the owner makes to what was read from a supplier's website."""
    company_name: str = Field(min_length=2, max_length=200)
    website: str = Field(default='', max_length=300)
    city: str = Field(default='', max_length=120)
    state: str = Field(default='', max_length=80)
    address: str = Field(default='', max_length=500)
    pincode: str = Field(default='', pattern=r'^(\d{6})?$')
    business_type: str = Field(default='', max_length=40)
    supplies: list[str] = Field(default_factory=list, max_length=30)
    emails: list[str] = Field(default_factory=list, max_length=20)
    phones: list[str] = Field(default_factory=list, max_length=20)
    contact_persons: list[PersonInput] = Field(default_factory=list, max_length=20)
    products: list[str] = Field(default_factory=list, max_length=300)

    @field_validator('emails')
    @classmethod
    def _emails(cls, v):
        out = []
        for e in v:
            e = e.strip().lower()
            if e and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', e): raise ValueError(f'{e} is not an e-mail address')
            if e and e not in out: out.append(e)
        return out

    @field_validator('phones')
    @classmethod
    def _phones(cls, v):
        out = []
        for p in v:
            p = p.strip()
            if p and len(re.sub(r'\D', '', p)) not in range(8, 14): raise ValueError(f'{p} is not a phone number')
            if p and p not in out: out.append(p)
        return out


class InviteInput(Input):
    email: str = Field(max_length=254, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    channel: Literal['email', 'manual'] = 'email'


class OptOutInput(Input):
    email: str = Field(default='', max_length=254)
    domain: str = Field(default='', max_length=200)
    reason: str = Field(default='', max_length=300)


def search_out(s, detail=False):
    out = {k: getattr(s, k) for k in ('id', 'categories', 'area', 'keywords', 'max_leads', 'status', 'stop_requested', 'created_at', 'started_at', 'finished_at',
                                      'candidates', 'leads_created', 'duplicates', 'sites_checked', 'web_searches', 'ai_input_tokens', 'ai_output_tokens', 'message')}
    if detail: out['log'] = s.log
    return out


def lead_out(l):
    return {k: getattr(l, k) for k in ('id', 'search_id', 'company_name', 'website', 'domain', 'city', 'state', 'summary', 'supplies', 'business_type', 'fit', 'score',
                                       'reasons', 'gstins', 'fssai', 'certifications', 'emails', 'phones', 'sources', 'pages_checked', 'status',
                                       'contact_persons', 'address', 'pincode', 'year_established', 'products',
                                       'duplicate_supplier_id', 'invite_email', 'invite_channel', 'invited_at', 'reviewed_at', 'note', 'created_at')}


def _lead(db, user, ident):
    l = db.get(m.Lead, ident)
    if not l or l.company_id != user.company_id: fail(404, 'lead_unavailable', 'This supplier lead is not available.')
    return l


@router.get('/status')
def status(user: User = Depends(view), db: Session = Depends(get_db)):
    from app.competitor_watch import ai as shared
    from app.onboarding.models import Settings as Registration
    s, reg = get_settings(), db.get(Registration, user.company_id)
    p = shared.provider()
    return {'search_ready': p in ('openai', 'gemini'), 'search_provider': p or '', 'model': s.supplier_finder_model or (s.gemini_model if p == 'gemini' else s.openai_model), 'max_searches': s.supplier_finder_max_searches,
            'mail_enabled': s.mail_enabled, 'registration_ready': bool(reg and reg.is_enabled),
            'registration_link': f"{s.frontend_base_url.rstrip('/')}/supplier-registration/{reg.slug}" if reg else ''}


@router.get('/searches')
def searches(page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    base = select(m.Search).where(m.Search.company_id == user.company_id)
    rows = db.scalars(base.order_by(m.Search.created_at.desc()).offset((page - 1) * 20).limit(20))
    return c.encode({'items': [search_out(s) for s in rows], 'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 20})


@router.post('/searches')
def create_search(data: SearchInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    if db.scalar(select(func.count()).select_from(m.Search).where(m.Search.company_id == user.company_id, m.Search.status.in_(['queued', 'running']))) >= 3:
        fail(409, 'too_many_searches', 'Three searches are already waiting or running. Let them finish first.')
    row = m.Search(company_id=user.company_id, created_by=user.id, categories=data.categories, area=data.area.strip(), keywords=data.keywords.strip(),
                   max_leads=data.max_leads, state_code=facts.state_for_area(data.area) or '')
    db.add(row); db.commit()
    return c.encode(search_out(row))


@router.get('/searches/{ident}')
def search_detail(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    s = db.get(m.Search, ident)
    if not s or s.company_id != user.company_id: fail(404, 'search_unavailable', 'This search is not available.')
    return c.encode(search_out(s, detail=True))


@router.post('/searches/{ident}/stop')
def stop_search(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    s = db.get(m.Search, ident)
    if not s or s.company_id != user.company_id: fail(404, 'search_unavailable', 'This search is not available.')
    if s.status == 'queued': s.status, s.message, s.finished_at = 'cancelled', 'Cancelled before it started.', utcnow()
    elif s.status == 'running': s.stop_requested = True
    else: fail(409, 'search_finished', 'This search has already finished.')
    db.commit()
    return c.encode(search_out(s))


@router.get('/leads')
def leads(status: Literal['all', 'new', 'approved', 'invited', 'rejected', 'duplicate', 'opted_out'] = 'new', search_id: uuid.UUID | None = None,
          q: str = Query(default='', max_length=100), city: str = Query(default='', max_length=80), group: str = Query(default='', max_length=80),
          page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    base = select(m.Lead).where(m.Lead.company_id == user.company_id)
    if city.strip() or group.strip():
        # City and product group are matched the same way the Coverage tab counts them.
        ids = [i for i, c_, sup in db.execute(select(m.Lead.id, m.Lead.city, m.Lead.supplies).where(m.Lead.company_id == user.company_id))
               if (not city.strip() or canon_city(c_).lower() == canon_city(city).lower())
               and (not group.strip() or group in {main_group(str(x)) for x in sup or []})]
        base = base.where(m.Lead.id.in_(ids))
    if status != 'all': base = base.where(m.Lead.status == status)
    if search_id: base = base.where(m.Lead.search_id == search_id)
    if q.strip(): t = f'%{q.strip()}%'; base = base.where(or_(m.Lead.company_name.ilike(t), m.Lead.domain.ilike(t), m.Lead.city.ilike(t), m.Lead.summary.ilike(t)))
    rows = db.scalars(base.order_by(m.Lead.score.desc(), m.Lead.created_at.desc()).offset((page - 1) * 20).limit(20))
    counts = dict(db.execute(select(m.Lead.status, func.count()).where(m.Lead.company_id == user.company_id).group_by(m.Lead.status)).all())
    return c.encode({'items': [lead_out(l) for l in rows], 'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 20, 'counts': counts})


CITY_ALIASES = {'delhi ncr': 'Delhi', 'new delhi': 'Delhi', 'navi mumbai': 'Mumbai', 'bombay': 'Mumbai', 'bangalore': 'Bengaluru', 'gurugram': 'Gurgaon',
                'calcutta': 'Kolkata', 'madras': 'Chennai', 'baroda': 'Vadodara', 'vizag': 'Visakhapatnam', 'trichy': 'Tiruchirappalli',
                'allahabad': 'Prayagraj', 'mysore': 'Mysuru', 'hubli': 'Hubballi-Dharwad', 'hubballi': 'Hubballi-Dharwad', 'dharwad': 'Hubballi-Dharwad',
                'kalyan': 'Kalyan-Dombivli', 'dombivli': 'Kalyan-Dombivli', 'pimpri': 'Pimpri-Chinchwad', 'chinchwad': 'Pimpri-Chinchwad',
                'vasai': 'Vasai-Virar', 'virar': 'Vasai-Virar', 'india': 'National', 'national': 'National', '': 'City not known'}


def canon_city(name: str | None) -> str:
    """The territory city a lead's city belongs to ('National' for suppliers that serve all of India)."""
    name = (name or '').strip()
    return CITY_ALIASES.get(name.lower(), name)


MAIN_GROUPS = ('Disposables & packaging', 'Cleaning, hygiene & tissue', 'Amenities, linen & uniforms', 'Tableware, glassware & smallwares',
               'Kitchen equipment & refrigeration', 'Furniture', 'Food & beverage distribution', 'Grocery & staples', 'Fruits & vegetables',
               'Meat, poultry & seafood', 'Bakery ingredients', 'Beverages', 'Farmers (FPO)')


def main_group(name: str) -> str:
    """Fold a detailed product group (e.g. 'PET containers') into one of the main coverage groups."""
    if name in MAIN_GROUPS: return name
    low = name.lower()
    if re.search(r'tissue|garbage|napkin|clean|hygien|sanit|mop', low): return 'Cleaning, hygiene & tissue'
    if re.search(r'packag|container|cup|plate|bowl|box|foil|bag|lid|straw|cutlery|tray|pouch|film|bagasse|toothpick|skewer|disposable|chafing|biodegrad', low):
        return 'Disposables & packaging'
    if re.search(r'linen|towel|amenit|uniform|toiletr', low): return 'Amenities, linen & uniforms'
    if re.search(r'crockery|glass|tableware|smallware', low): return 'Tableware, glassware & smallwares'
    if re.search(r'kitchen|refrigerat|oven|equipment', low): return 'Kitchen equipment & refrigeration'
    return 'Other'


@router.get('/coverage')
def coverage(user: User = Depends(view), db: Session = Depends(get_db)):
    """Supplier leads per city and product group, next to each city's sales territories.
    The target follows the owner's rule: 2 full-range suppliers for each A or B grade territory, 1 for each C grade territory."""
    from app.market_data.models import MarketTerritory
    cities: dict[str, dict] = {}
    def city(name):
        return cities.setdefault(name, {'city': name, 'grade': '', 'territories': 0, 'target': 0, 'leads': 0, 'approved': 0, 'groups': {}})
    for name, grade, n in db.execute(select(MarketTerritory.city, MarketTerritory.grade, func.count()).where(MarketTerritory.company_id == user.company_id)
                                     .group_by(MarketTerritory.city, MarketTerritory.grade)):
        row = city(name)
        row['grade'] = min(row['grade'] or grade, grade)
        row['territories'] += n
        row['target'] += n * (2 if grade in ('A', 'B') else 1)
    groups: dict[str, int] = {}
    leads = db.execute(select(m.Lead.city, m.Lead.status, m.Lead.supplies).where(m.Lead.company_id == user.company_id,
                                                                                  m.Lead.status.in_(['new', 'approved', 'invited'])))
    for name, status, supplies in leads:
        row = city(canon_city(name))
        row['leads'] += 1
        row['approved'] += status in ('approved', 'invited')
        for g in {main_group(str(x)) for x in supplies or []}:
            row['groups'][g] = row['groups'].get(g, 0) + 1
            groups[g] = groups.get(g, 0) + 1
    order = {'A': 0, 'B': 1, 'C': 2, '': 3}
    rows = sorted(cities.values(), key=lambda r: (r['city'] in ('National', 'City not known'), r['city'] == 'City not known', order.get(r['grade'], 3), -r['territories'], r['city']))
    return {'groups': [g for g in (*MAIN_GROUPS, 'Other') if g in groups], 'cities': rows,
            'totals': {'territories': sum(r['territories'] for r in rows), 'target': sum(r['target'] for r in rows), 'leads': sum(r['leads'] for r in rows),
                       'approved': sum(r['approved'] for r in rows)}}


@router.post('/leads/{ident}/review')
def review(ident: uuid.UUID, data: ReviewInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    l = _lead(db, user, ident)
    if l.status in ('invited', 'opted_out'): fail(409, 'lead_closed', 'This supplier has already been invited or has opted out.')
    if l.status == 'duplicate' and data.status == 'approved': fail(409, 'lead_duplicate', 'This company is already one of your suppliers.')
    l.status, l.reviewed_by, l.reviewed_at = data.status, user.id, utcnow()
    if data.note.strip(): l.note = data.note.strip()
    db.commit()
    return c.encode(lead_out(l))


@router.put('/leads/{ident}')
def edit_lead(ident: uuid.UUID, data: LeadEdit, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Correct a lead by hand. Facts that are kept keep the page they came from; new or changed ones are marked as entered by hand."""
    l = _lead(db, user, ident)
    by_hand = 'entered by hand'
    website = data.website.strip()
    if website and not re.match(r'^https?://', website): website = 'https://' + website
    domain = domain_of(website) if website else ''
    if domain and domain != l.domain and db.scalar(select(m.Lead.id).where(m.Lead.company_id == user.company_id, m.Lead.domain == domain, m.Lead.id != l.id).limit(1)):
        fail(409, 'lead_exists', f'Another lead already has the website {domain}.')
    old_emails = {e['email']: e for e in l.emails or []}
    old_phones = {p['phone']: p for p in l.phones or []}
    old_people = {p['name']: p for p in l.contact_persons or []}
    old_products = {p['name']: p for p in l.products or []}
    l.company_name, l.website, l.domain = data.company_name.strip(), website, domain
    l.city, l.state, l.address, l.pincode, l.business_type = data.city.strip(), data.state.strip(), data.address.strip(), data.pincode, data.business_type.strip()
    l.supplies = [x.strip() for x in data.supplies if x.strip()]
    l.emails = [old_emails.get(e) or {'email': e, 'kind': facts.business_email(e, domain), 'source': by_hand} for e in data.emails]
    l.phones = [old_phones.get(p) or {'phone': p, 'source': by_hand} for p in data.phones]
    l.contact_persons = [{**old_people[p.name.strip()], 'designation': p.designation.strip()} if p.name.strip() in old_people
                         else {'name': p.name.strip(), 'designation': p.designation.strip(), 'source': by_hand} for p in data.contact_persons]
    names = list(dict.fromkeys(x.strip() for x in data.products if x.strip()))
    l.products = [old_products.get(n) or {'name': n, 'category': '', 'specs': '', 'url': ''} for n in names]
    db.commit()
    return c.encode(lead_out(l))


def invitation(db, user, lead, link, optout):
    company = db.get(Company, user.company_id)
    us = company.name if company else 'NexaHORECA'
    subject = f'Invitation to register as a supplier with {us}'
    body = (f'Hello {lead.company_name} team,\n\n'
            f'While looking for suppliers{" of " + ", ".join(lead.supplies[:3]) if lead.supplies else ""}, we found your business on '
            f'{lead.website or "the web"}. {us} supplies hotels, restaurants, cafes and caterers, and we would like to invite you to register as a supplier.\n\n'
            f'Register here (free, about 10 minutes): {link}\n\n'
            'Our purchasing team reviews every registration and will get in touch about next steps.\n\n'
            f'If you would rather not hear from us, use this link and we will not contact you again: {optout}\n\n'
            f'Regards,\nPurchasing team, {us}')
    return subject, body


@router.post('/leads/{ident}/invite')
def invite(ident: uuid.UUID, data: InviteInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    """One invitation per supplier: an approved lead, a published business address, never an opted-out address or domain."""
    from app.onboarding.models import Settings as Registration
    l = _lead(db, user, ident)
    if l.status == 'invited' or l.invited_at: fail(409, 'already_invited', f'{l.company_name} was already invited on {l.invited_at:%d %b %Y}. Each supplier is invited only once.')
    if l.status != 'approved': fail(409, 'lead_not_approved', 'Approve the lead before inviting it.')
    email = data.email.strip().lower()
    if email not in [e['email'] for e in l.emails]: fail(422, 'email_not_published', 'Invite only an address published on the supplier\'s own website.')
    if opted_out(db, user.company_id, email=email, domain=email.split('@')[1]) or (l.domain and opted_out(db, user.company_id, domain=l.domain)):
        l.status = 'opted_out'; db.commit(); fail(409, 'opted_out', 'This supplier has opted out of invitations.')
    if db.scalar(select(m.Lead.id).where(m.Lead.company_id == user.company_id, func.lower(m.Lead.invite_email) == email, m.Lead.id != l.id).limit(1)):
        fail(409, 'already_invited', 'This e-mail address was already invited through another lead.')
    reg = db.get(Registration, user.company_id)
    if not reg or not reg.is_enabled: fail(409, 'registration_closed', 'Turn on supplier self-registration (Supplier onboarding › Registration settings) before inviting suppliers.')
    s = get_settings(); base = s.frontend_base_url.rstrip('/')
    token = secrets.token_urlsafe(32)
    link, optout = f'{base}/supplier-registration/{reg.slug}', f'{base}/supplier-opt-out/{token}'
    subject, body = invitation(db, user, l, link, optout)
    if data.channel == 'email':
        if not s.mail_enabled: fail(409, 'mail_not_configured', 'E-mail sending is not set up on the server. Copy the invitation and send it yourself, then choose "Mark as sent".')
        from app.services.mail import submit, reserved_address
        if reserved_address(email): fail(422, 'reserved_address', 'This address cannot receive mail.')
        msg = EmailMessage(); msg['Subject'] = subject; msg['From'] = f'{s.mail_from_name} <{s.mail_from_email}>'; msg['To'] = email
        msg['List-Unsubscribe'] = f'<{optout}>'; msg.set_content(body)
        try: submit(msg, s)
        except Exception as e: fail(502, 'mail_failed', f'The invitation could not be sent ({type(e).__name__}). Nothing was recorded; try again later.')
    l.status, l.invite_email, l.invite_token, l.invite_channel, l.invited_at = 'invited', email, token, data.channel, utcnow()
    db.commit()
    return c.encode({**lead_out(l), 'invitation': {'subject': subject, 'body': body, 'to': email}})


@router.post('/leads/{ident}/invitation-preview')
def invitation_preview(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    """The text that would be sent (opt-out link shown as a placeholder until the invitation is recorded)."""
    from app.onboarding.models import Settings as Registration
    l = _lead(db, user, ident); reg = db.get(Registration, user.company_id); base = get_settings().frontend_base_url.rstrip('/')
    subject, body = invitation(db, user, l, f'{base}/supplier-registration/{reg.slug if reg else "…"}', f'{base}/supplier-opt-out/(personal link added when sent)')
    return {'subject': subject, 'body': body}


@router.get('/optouts')
def optouts(user: User = Depends(view), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.OptOut).where(m.OptOut.company_id == user.company_id).order_by(m.OptOut.created_at.desc()).limit(500))
    return c.encode([{'id': o.id, 'email': o.email, 'domain': o.domain, 'reason': o.reason, 'source': o.source, 'created_at': o.created_at} for o in rows])


@router.post('/optouts')
def add_optout(data: OptOutInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    email, domain = data.email.strip().lower(), domain_of(data.domain) if data.domain.strip() else ''
    if not email and not domain: fail(422, 'optout_empty', 'Enter an e-mail address or a website domain.')
    if not db.scalar(select(m.OptOut.id).where(m.OptOut.company_id == user.company_id, m.OptOut.email == email, m.OptOut.domain == domain)):
        db.add(m.OptOut(company_id=user.company_id, email=email, domain=domain, reason=data.reason.strip(), source='manual'))
    for l in db.scalars(select(m.Lead).where(m.Lead.company_id == user.company_id, m.Lead.status.in_(['new', 'approved']))):
        if (domain and l.domain == domain) or (email and email in [e['email'] for e in l.emails]): l.status = 'opted_out'
    db.commit()
    return {'added': True}


@router.delete('/optouts/{ident}')
def remove_optout(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    o = db.get(m.OptOut, ident)
    if not o or o.company_id != user.company_id: fail(404, 'optout_unavailable', 'Not found.')
    if o.source == 'link': fail(409, 'optout_by_supplier', 'The supplier opted out themselves; this cannot be undone here.')
    db.delete(o); db.commit()
    return {'removed': True}


def _by_token(db, token):
    l = db.scalar(select(m.Lead).where(m.Lead.invite_token == token)) if 20 <= len(token) <= 64 else None
    if not l: fail(404, 'invite_unavailable', 'This link is not valid.')
    return l


@public.get('/{token}')
def public_invite(token: str, db: Session = Depends(get_db)):
    l = _by_token(db, token); company = db.get(Company, l.company_id)
    return {'from': company.name if company else 'NexaHORECA', 'supplier': l.company_name, 'opted_out': l.status == 'opted_out'}


@public.post('/{token}/opt-out')
def public_optout(token: str, db: Session = Depends(get_db)):
    """The supplier asks not to be contacted again: the address and its domain are suppressed for good."""
    l = _by_token(db, token)
    for email, domain in ((l.invite_email, ''), ('', l.domain)):
        if (email or domain) and not db.scalar(select(m.OptOut.id).where(m.OptOut.company_id == l.company_id, m.OptOut.email == email, m.OptOut.domain == domain)):
            db.add(m.OptOut(company_id=l.company_id, email=email, domain=domain, reason=f'Opted out from the invitation to {l.company_name}', source='link'))
    l.status = 'opted_out'; db.commit()
    return {'opted_out': True}
