"""RECLAIM accounts. Anyone (a person or a business) registers and can ask for services at once. Offering services is a separate
application (PAN, ID and qualification documents) that staff approve; a business whose GST check passes can be approved automatically.
An approved provider's owner invites up to five team members, and pays a monthly subscription to see requests for subscription services."""
import calendar
import io
import phonenumbers
import re
import secrets
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, File, Path, Query, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener
from pydantic import EmailStr, Field, field_validator, model_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail, hash_token, password_hasher, password_rule, validate_password
from app.db.models import AuditEvent, AuthSession, Role, User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit, check_version, cipher, company_record
from app.onboarding.service import lock_company, throttle
from app.sales import common as c
from app.services import gst_check
from app.services.access import permission_codes
from app.supplier_finder.facts import gstin_status
from . import models as m
from .service import CATEGORIES, PlaceNames, adopt_place, ensure_setup, place_row, places_out, search_places, service_text
from .routes import Adopt
from .places import Place, place, place_out

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM accounts'])
view, review, finance, portal = (require_permission(p) for p in ('reclaim.view', 'reclaim.review', 'reclaim.finance', 'reclaim.portal'))
TERMS_VERSION = 'pilot-2026-12'
TEAM_LIMIT = 5             # team members besides the owner
INVITE_DAYS = 7
APPLYING = ('none', 'returned', 'rejected')          # a provider application can be (re)sent from these
RITUAL = ('temple', 'ancestral', 'shanti', 'home')   # services that need a priest's qualification document
FAMILY = 'family'   # family care: staff check a police verification before the provider sees any family care request
POLICE_HELP = 'Upload your police verification certificate (from your police station, or the citizen portal of your state police). Family care needs it.'
POLICE_CONFIRM = 'Open the police verification certificate, check that it is genuine and in their name, and confirm it before approving family care.'


def family_in(db, ids):
    """Whether these services include family care."""
    ids = [uuid.UUID(str(i)) for i in ids or []]
    return bool(ids) and FAMILY in set(db.scalars(select(m.Service.category).where(m.Service.id.in_(ids))))
DOCUMENT_TYPES = {'application/pdf': '.pdf', 'image/jpeg': '.jpg', 'image/png': '.png', 'image/gif': '.gif', 'image/webp': '.webp', 'image/bmp': '.bmp'}   # what may be uploaded
register_heif_opener()   # iPhone photos (HEIC) are opened, then kept as JPEG
IMAGE_FORMATS = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'GIF': 'image/gif', 'WEBP': 'image/webp', 'BMP': 'image/bmp'}
PROVIDER_TEXT = {'none': '', 'pending': 'SevaSutra is checking your application to offer services.',
                 'returned': 'SevaSutra asked you to change your application to offer services. Update it and send it again.',
                 'rejected': 'Your application to offer services was not approved.', 'approved': ''}
SUSPENDED_TEXT = 'Your account is suspended. Contact SevaSutra.'
AUTO_NOTE = 'Approved automatically: the GSTIN is active on the GST register and the legal name matches.'


def mobile(value: str) -> str:
    """A phone number from any country, stored with its country code (+919820012345, +966531815726). Indian numbers may omit +91."""
    try: number = phonenumbers.parse(value, 'IN')
    except phonenumbers.NumberParseException: number = None
    if not number or not phonenumbers.is_valid_number(number):
        raise ValueError('Enter a valid mobile number. Outside India, start with your country code, e.g. +966 53 181 5726')
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


class Profile(Input):
    holder: Literal['individual', 'business'] = 'individual'
    legal_name: str = Field(min_length=2, max_length=200)       # full name, or registered business name
    trade_name: str = Field(default='', max_length=200)
    gstin: str = Field(default='', max_length=15)
    contact_name: str = Field(default='', max_length=150)
    phone: str = Field(min_length=6, max_length=24)
    address: str = Field(min_length=10, max_length=500)
    country: str = Field(default='IN', pattern=r'^[A-Z]{2}$')
    city_id: uuid.UUID | None = None          # in India: a city RECLAIM serves
    city_name: str = Field(default='', max_length=120)   # abroad: where the person lives
    pincode: str = Field(default='', max_length=12)

    @field_validator('phone')
    @classmethod
    def phone_ok(cls, value): return mobile(value)

    @model_validator(mode='after')
    def holder_rules(self):
        if self.country == 'IN':
            if not self.city_id: raise ValueError('Choose your city')
            if not re.fullmatch(r'[1-9]\d{5}', self.pincode): raise ValueError('Enter a 6-digit PIN code')
            self.city_name = ''
        else:
            if len(self.city_name) < 2: raise ValueError('Enter the city where you live')
            if not re.fullmatch(r'[A-Za-z0-9 -]{0,12}', self.pincode): raise ValueError('Enter a valid postal code')
            self.city_id = None
            if self.holder == 'business': raise ValueError('Businesses register from India, with their GSTIN')
        if self.holder == 'business':
            status = gstin_status(self.gstin)
            if not status['valid']: raise ValueError(f"GSTIN: {status['problem'] or 'required for a business'}")
            self.gstin = status['gstin']
            if len(self.contact_name) < 2: raise ValueError('Give the name of the contact person')
        else:
            self.gstin, self.trade_name = '', ''
            self.contact_name = self.legal_name
        return self


class Registration(Profile):
    phone_token: str = Field(min_length=20, max_length=100)    # from verifying the mobile number (phone.py); the number comes from it
    phone: str = Field(default='', max_length=24)
    location: Place                                            # where the phone is now; required, for fraud checks (staff only)
    email: EmailStr | None = None                              # optional: for emailed updates
    password: str = Field(default='', max_length=128)          # optional: only for signing in with email as well
    accept_terms: bool
    notify_whatsapp: bool = False   # an explicit opt-in, as WhatsApp requires


class Notifications(Input):
    email: bool
    whatsapp: bool


class ProfileEdit(Profile):
    version: int


class Application(Input):
    pan: str = Field(min_length=10, max_length=10)
    service_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)     # may be empty if they suggested their own service
    city_ids: list[uuid.UUID] = Field(min_length=1, max_length=80)                 # places they serve: cities, towns, areas, temples
    experience: str = Field(min_length=20, max_length=2000)
    qualification: str = Field(default='', max_length=2000)
    version: int

    @field_validator('pan', mode='before')
    @classmethod
    def pan_ok(cls, value):
        value = str(value or '').strip().upper()
        if not re.fullmatch(r'[A-Z]{5}\d{4}[A-Z]', value): raise ValueError('Enter a valid 10-character PAN, like ABCDE1234F')
        return value


class Offer(Input):
    service_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)
    city_ids: list[uuid.UUID] = Field(min_length=1, max_length=80)
    version: int


class Additions(Input):
    action: Literal['approve', 'decline']
    note: str = Field(default='', max_length=1000)
    police_confirmed: bool = False
    version: int

    @model_validator(mode='after')
    def reason_given(self):
        if self.action == 'decline' and len(self.note) < 10: raise ValueError('Give a reason of at least 10 characters; the person sees it')
        return self


class Invite(Input):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)


class Join(Input):
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=1, max_length=128)


class Decision(Input):
    action: Literal['approve', 'return', 'reject', 'suspend', 'reinstate']
    note: str = Field(default='', max_length=1000)
    gst_confirmed: bool = False
    police_confirmed: bool = False   # the reviewer checked the police verification (family care)
    version: int

    @model_validator(mode='after')
    def reason_given(self):
        if self.action != 'approve' and len(self.note) < 10: raise ValueError('Give a reason of at least 10 characters; the person sees it')
        return self


class Payment(Input):
    months: int = Field(ge=1, le=12)
    reference: str = Field(min_length=3, max_length=120)      # UPI or bank reference, receipt number


# ---------- shared rules ----------

def open_settings(db):
    """The company whose RECLAIM is open. Only one can be open at a time, so the public pages need no company address."""
    row = db.scalar(select(m.Settings).where(m.Settings.is_open))
    if not row: fail(404, 'reclaim_closed', 'SevaSutra is not taking registrations at the moment.')
    return row


def active(db, model, company_id, ids):
    rows = list(db.scalars(select(model).where(model.company_id == company_id, model.is_active, model.id.in_(ids)))) if ids else []
    return rows if len(rows) == len(set(ids)) else None


def check_profile(db, company_id, data, exclude=None):
    values = data.model_dump(include=set(Profile.model_fields))
    if data.city_id and not active(db, m.City, company_id, [data.city_id]): fail(422, 'city_not_served', 'Choose one of the cities SevaSutra serves.')
    if data.gstin and db.scalar(select(m.Account.id).where(m.Account.company_id == company_id, m.Account.gstin == data.gstin, m.Account.id != (exclude or uuid.uuid4())).limit(1)):
        fail(409, 'gstin_registered', 'A business with this GSTIN is already registered. Ask its owner to invite you, or contact SevaSutra.')
    return values


def portal_role(db, code='reclaim_requester'):
    role = db.scalar(select(Role).where(Role.company_id.is_(None), Role.code == code))
    if not role: fail(503, 'reclaim_not_installed', 'RECLAIM roles are not installed. Ask an administrator to run the setup.')
    return role


def new_user(db, company_id, email, full_name, password, role='reclaim_requester'):
    """email may be empty for people who sign in by mobile (they get an address that is never mailed); password empty: none usable."""
    if password: validate_password(password)
    if email and db.scalar(select(User.id).where(func.lower(User.email) == email.lower())):
        fail(409, 'email_in_use', 'This email is already registered. Sign in, or use a different email.')
    email = email.lower() if email else f'{uuid.uuid4().hex}@phone.reclaim.invalid'
    user = User(company_id=company_id, email=email, full_name=full_name, password_hash=password_hasher.hash(password or secrets.token_urlsafe(48)), roles=[portal_role(db, role)])
    db.add(user); db.flush()
    return user


def names(db, model, ids):
    return [x.name for x in db.scalars(select(model).where(model.id.in_([uuid.UUID(str(i)) for i in ids])).order_by(model.name))] if ids else []


def name_of(a): return a.trade_name or a.legal_name


def subscription_until(db, account_id, today=None):
    """The last paid day of an active subscription, or None."""
    today = today or date.today()
    return db.scalar(select(func.max(m.Subscription.ends_on)).where(m.Subscription.account_id == account_id, m.Subscription.status == 'active',
                                                                    m.Subscription.starts_on <= today, m.Subscription.ends_on >= today))


def city_label(db, a):
    """The city served, or for someone abroad their city and country code (screens show the country's name)."""
    return db.get(m.City, a.city_id).name if a.city_id else f'{a.city_name}, {a.country}'


def has_selfie(db, a): return bool(db.scalar(select(m.Document.id).where(m.Document.account_id == a.id, m.Document.kind == 'selfie').limit(1)))


def subscription_required(db, company_id):
    """Providers need a paid subscription for subscription services only while the fee is above zero."""
    return (db.scalar(select(m.Settings.subscription_fee).where(m.Settings.company_id == company_id)) or 0) > 0


def account_out(db, a, staff=False):
    out = {k: getattr(a, k) for k in ('id', 'code', 'holder', 'status', 'provider_status', 'legal_name', 'trade_name', 'gstin', 'contact_name', 'phone', 'email',
                                      'address', 'pincode', 'country', 'city_id', 'city_name', 'service_ids', 'city_ids', 'experience', 'qualification', 'pan_last4', 'submitted_at',
                                      'review_note', 'reviewed_at', 'requested_service_ids', 'notify_email', 'notify_whatsapp', 'about', 'languages', 'qualification_checked_at', 'police_checked_at', 'version')}
    out.update(name=name_of(a), requested_services=names(db, m.Service, a.requested_service_ids or []), city=city_label(db, a), services=names(db, m.Service, a.service_ids), work_cities=names(db, m.City, a.city_ids),
               subscribed_until=subscription_until(db, a.id), subscription_needed=subscription_required(db, a.company_id))
    if staff:
        city = db.get(m.City, a.city_id) if a.city_id else None; gst = gstin_status(a.gstin) if a.gstin else {'state': ''}
        out.update(has_selfie=bool(db.scalar(select(m.Document.id).where(m.Document.account_id == a.id, m.Document.kind == 'selfie').limit(1))),
                   gst_state=gst['state'], gst_state_matches=not a.gstin or not city or gst['state'].lower() == city.state.lower(), gst_confirmed_at=a.gst_confirmed_at,
                   gst_outcome=a.gst_outcome, gst_check=a.gst_check, gst_auto_ready=gst_check.configured() and bool(a.gstin),
                   terms_version=a.terms_version, terms_accepted_at=a.terms_accepted_at, registered_from=place_out(a.registered_at_place),
                   needs_police=family_in(db, a.service_ids), requested_needs_police=family_in(db, a.requested_service_ids))
    return out


def member_out(x):
    expired = x.status == 'invited' and x.invite_expires_at <= utcnow()
    return {'id': x.id, 'full_name': x.full_name, 'email': x.email, 'role': x.role, 'status': 'expired' if expired else x.status,
            'invite_expires_at': x.invite_expires_at, 'joined_at': x.joined_at}


def document_out(d): return {k: getattr(d, k) for k in ('id', 'kind', 'filename', 'content_type', 'size', 'created_at')}


def membership(db, user):
    """The account this signed-in person belongs to."""
    row = db.scalar(select(m.Member).where(m.Member.user_id == user.id, m.Member.status == 'active'))
    if not row: fail(403, 'reclaim_no_account', 'This sign-in is not linked to a SevaSutra account.')
    return row, db.get(m.Account, row.account_id)


def usable(db, user, owner=False):
    """The account may be used at all: not suspended (and the owner, when asked)."""
    member, account = membership(db, user)
    if account.status != 'active': fail(403, 'account_suspended', SUSPENDED_TEXT)
    if owner and member.role != 'owner': fail(403, 'owner_only', 'Only the account owner can do this.')
    return member, account


def provider(db, user, owner=False):
    """Offering services: the provider application must be approved."""
    member, account = usable(db, user, owner)
    if account.provider_status != 'approved':
        fail(403, 'provider_not_approved', PROVIDER_TEXT[account.provider_status] or 'Apply to offer services first. SevaSutra checks every provider before they can take work.')
    return member, account


def team_used(db, account_id):
    return db.scalar(select(func.count()).select_from(m.Member).where(
        m.Member.account_id == account_id, m.Member.role == 'member',
        or_(m.Member.status == 'active', (m.Member.status == 'invited') & (m.Member.invite_expires_at > utcnow()))))


def end_access(db, user_id):
    db.execute(update(User).where(User.id == user_id).values(is_active=False))
    db.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))


def event(db, a, action, after, actor=None, request_id=''):
    db.add(AuditEvent(company_id=a.company_id, actor_id=actor.id if actor else None, request_id=request_id or str(uuid.uuid4()), action=action,
                      entity_type='reclaim_accounts', entity_id=str(a.id), after_data=c.encode(after)))


def run_gst_check(db, account_id, request_id, actor=None):
    """Ask the GST register (outside any lock) and record the answer. A business's provider application waiting for review is approved
    when the check passes and RECLAIM allows it; a person's application always waits for a reviewer."""
    a = db.get(m.Account, account_id)
    if not a.gstin: return a
    result = gst_check.check(a.gstin, a.legal_name, a.trade_name)
    a = db.scalar(select(m.Account).where(m.Account.id == account_id).with_for_update().execution_options(populate_existing=True))
    a.gst_outcome, a.gst_check = result['outcome'], result
    event(db, a, 'reclaim.account.gst_checked', {'outcome': result['outcome'], 'problem': result.get('problem', '')}, actor, request_id)
    settings = db.get(m.Settings, a.company_id)
    if result['outcome'] == 'verified':
        a.gst_confirmed_by, a.gst_confirmed_at = None, utcnow()
        if a.provider_status == 'pending' and a.holder == 'business' and settings and settings.auto_approve and documents_ready(db, a) is None and not family_in(db, a.service_ids):   # a person checks a police verification
            a.provider_status, a.review_note, a.reviewed_by, a.reviewed_at = 'approved', AUTO_NOTE, None, utcnow()
            a.version += 1
            event(db, a, 'reclaim.account.decision.auto_approve', {'review_note': AUTO_NOTE}, None, request_id)
            lock_company(db, a.company_id); apply_offer(db, a, None, request_id)
    db.commit()
    return a


def documents_ready(db, a):
    """What is missing from a provider application, or None."""
    kinds = set(db.scalars(select(m.Document.kind).where(m.Document.account_id == a.id)))
    if 'selfie' not in kinds: return 'Take your live photo first.'
    if 'pan' not in kinds: return 'Upload a photo or PDF of your PAN card.'
    if a.holder == 'individual' and 'id_proof' not in kinds: return 'Upload a photo or PDF of a photo ID (driving licence, passport or voter ID).'
    categories = set(db.scalars(select(m.Service.category).where(m.Service.id.in_([uuid.UUID(str(i)) for i in a.service_ids or []]))))
    if categories & set(RITUAL) and 'qualification' not in kinds: return "Upload proof of your training as a priest (a certificate, or a letter from the temple or pathshala)."
    if FAMILY in categories and 'police' not in kinds: return POLICE_HELP
    return None


def apply_offer(db, a, actor, request_id):
    """Give a newly approved provider the free months of the first running offer with places left. Once per account.
    The caller holds the company lock, so two approvals cannot take the last place."""
    if db.scalar(select(m.Subscription.id).where(m.Subscription.account_id == a.id, m.Subscription.offer_id.is_not(None)).limit(1)): return None
    today = date.today()
    offers = db.scalars(select(m.Offer).where(m.Offer.company_id == a.company_id, m.Offer.is_active, m.Offer.starts_on <= today,
                                              or_(m.Offer.ends_on.is_(None), m.Offer.ends_on >= today)).order_by(m.Offer.starts_on, m.Offer.created_at))
    for offer in offers:
        used = db.scalar(select(func.count(func.distinct(m.Subscription.account_id))).where(m.Subscription.offer_id == offer.id))
        if offer.max_providers is not None and used >= offer.max_providers: continue
        last = db.scalar(select(func.max(m.Subscription.ends_on)).where(m.Subscription.account_id == a.id, m.Subscription.status == 'active'))
        start = max(today, last + timedelta(days=1)) if last else today
        row = m.Subscription(company_id=a.company_id, account_id=a.id, starts_on=start, ends_on=month_after(start, offer.free_months), amount=Decimal('0'),
                             reference=f'Offer: {offer.name}'[:120], recorded_by=actor.id if actor else None, offer_id=offer.id, status='active')
        db.add(row); db.flush()
        event(db, a, 'reclaim.subscription.offer', {'offer': offer.name, 'from': row.starts_on, 'to': row.ends_on}, actor, request_id)
        return row
    return None


def month_after(day, months):
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1])) - timedelta(days=1)


# ---------- public: sign-up and invitations ----------

@router.get('/public/options')
def options(db: Session = Depends(get_db)):
    s = open_settings(db)
    services = db.scalars(select(m.Service).where(m.Service.company_id == s.company_id, m.Service.is_active).order_by(m.Service.category, m.Service.name))
    return {'terms_version': TERMS_VERSION, 'password_rule': password_rule(), 'password_min_length': get_settings().password_min_length, 'categories': CATEGORIES,
            'services': [service_text(x, ('id', 'name', 'description', 'rules', 'category')) for x in services]}


@router.get('/public/places')
def public_places(response: Response, db: Session = Depends(get_db)):
    """The place list for sign-up (every listed Indian city, town and area). Public information."""
    s = open_settings(db); ensure_setup(db, s.company_id)
    response.headers['Cache-Control'] = 'public, max-age=600'
    return c.encode(places_out(db, s.company_id))


@router.get('/public/places/search')
def public_search_places(q: str = Query(min_length=2, max_length=60), db: Session = Depends(get_db)):
    s = open_settings(db)
    return c.encode({'items': search_places(db, s.company_id, q)})


@router.post('/public/places/adopt')
def public_adopt_place(data: Adopt, request: Request, db: Session = Depends(get_db)):
    """Someone signing up chose an area from the post office list, or a temple: it joins the place list (at most 60 an hour from one address)."""
    s = open_settings(db); lock_company(db, s.company_id)
    throttle(db, s.company_id, 'reclaim-place:' + (request.client.host if request.client else 'unknown'), 60)
    row = adopt_place(db, s.company_id, data.locality_id, data.temple_id)
    if not row: fail(404, 'record_not_found', 'This place is not in the list.')
    out = place_row(db, row); db.commit()
    return c.encode(out)


@router.post('/public/register')
def register(data: Registration, request: Request, db: Session = Depends(get_db)):
    s = open_settings(db); company_id = s.company_id
    lock_company(db, company_id)
    throttle(db, company_id, 'reclaim-register:' + (request.client.host if request.client else 'unknown'), 20)
    if not data.accept_terms: fail(422, 'terms_required', 'Accept the SevaSutra terms and safety rules to register.')
    from .phone import member_by_phone, proven_phone
    proof = proven_phone(db, data.phone_token)
    if not proof or proof.company_id != company_id: fail(409, 'phone_unverified', 'Verify your mobile number again: the code was for an earlier visit.')
    if member_by_phone(db, proof.phone): fail(409, 'phone_registered', 'This mobile number already has a SevaSutra account. Sign in with it.')
    data.phone = proof.phone
    values = check_profile(db, company_id, data)
    values.pop('notify_whatsapp', None)
    user = new_user(db, company_id, str(data.email) if data.email else '', data.contact_name, data.password)
    count = db.scalar(select(func.count()).select_from(m.Account).where(m.Account.company_id == company_id))
    now = utcnow()
    email = str(data.email).lower() if data.email else ''
    account = m.Account(company_id=company_id, code=f'RCL-{count + 1:05d}', status='active', provider_status='none', email=email, notify_whatsapp=data.notify_whatsapp,
                        notify_email=bool(email), terms_version=TERMS_VERSION, terms_accepted_at=now, submitted_at=now, review_note='', version=1,
                        registered_at_place=place(data.location), **values)
    db.add(account); db.flush()
    db.add(m.Member(company_id=company_id, account_id=account.id, user_id=user.id, email=email, full_name=user.full_name, role='owner', status='active', joined_at=now, phone=proof.phone))
    proof.used_at = now
    audit(db, user, request.state.request_id, 'reclaim.account.registered', 'reclaim_accounts', account.id, None, account_out(db, account))
    from app.services import auth
    session = auth.start_session(db, user, auth.APP); pair = auth.issue_pair(db, user, session)   # signed in straight away, on this phone
    db.commit()
    run_gst_check(db, account.id, request.state.request_id)
    return {'code': account.code, **pair.model_dump(mode='json')}


def invitation(db, token, lock=False):
    q = select(m.Member).where(m.Member.invite_token_hash == hash_token(token), m.Member.status == 'invited')
    row = db.scalar(q.with_for_update() if lock else q)
    account = row and db.get(m.Account, row.account_id)
    if not row or row.invite_expires_at <= utcnow() or account.provider_status != 'approved' or account.status != 'active':
        fail(404, 'invitation_invalid', 'This invitation has expired or was cancelled. Ask the account owner for a new one.')
    return row, account


TOKEN = Path(min_length=20, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')


@router.get('/public/invitations/{token}')
def show_invitation(token: str = TOKEN, db: Session = Depends(get_db)):
    row, account = invitation(db, token)
    return {'business': name_of(account), 'email': row.email, 'full_name': row.full_name, 'expires_at': row.invite_expires_at,
            'password_rule': password_rule(), 'password_min_length': get_settings().password_min_length}


@router.post('/public/invitations/{token}/accept')
def accept_invitation(data: Join, request: Request, token: str = TOKEN, db: Session = Depends(get_db)):
    row, account = invitation(db, token, lock=True)
    lock_company(db, account.company_id)
    user = new_user(db, account.company_id, row.email, data.full_name, data.password, 'reclaim_provider')
    row.user_id, row.full_name, row.status, row.invite_token_hash, row.joined_at = user.id, data.full_name, 'active', None, utcnow()
    audit(db, user, request.state.request_id, 'reclaim.member.joined', 'reclaim_accounts', account.id, None, member_out(row))
    db.commit()
    return {'email': user.email}


# ---------- portal: own account, provider application, documents, team ----------

@router.get('/portal/business')
def my_account(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = membership(db, user)
    if member.role != 'owner': fail(403, 'owner_only', 'Only the account owner can see the account details.')
    docs = db.scalars(select(m.Document).where(m.Document.account_id == account.id).order_by(m.Document.created_at))
    return c.encode({**account_out(db, account), 'documents': [document_out(d) for d in docs], 'can_apply': account.provider_status in APPLYING and account.status == 'active'})


@router.put('/portal/business')
def edit_account(data: ProfileEdit, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Contact details can change at any time. Changing the GSTIN of an approved provider sends the application back for review."""
    member, account = usable(db, user, owner=True)
    c.lock(db, user); db.refresh(account, with_for_update=True)
    check_version(account, data.version); before = account_out(db, account)
    values = check_profile(db, account.company_id, data, account.id)
    if values['holder'] != account.holder: fail(409, 'holder_locked', 'An account cannot change between a person and a business. Register again instead.')
    gst_changed = values['gstin'] != account.gstin or values['legal_name'] != account.legal_name
    for key, value in values.items(): setattr(account, key, value)
    if gst_changed:
        account.gst_outcome, account.gst_check, account.gst_confirmed_by, account.gst_confirmed_at = '', {}, None, None
        if account.provider_status == 'approved': account.provider_status, account.submitted_at = 'pending', utcnow()
    account.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.account.updated', 'reclaim_accounts', account.id, before, account_out(db, account))
    db.commit()
    if gst_changed: run_gst_check(db, account.id, request.state.request_id)
    return my_account(user, db)


@router.put('/portal/provider')
def apply(data: Application, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """Send (or send again) the application to offer services."""
    member, account = usable(db, user, owner=True)
    c.lock(db, user); db.refresh(account, with_for_update=True)
    check_version(account, data.version)
    if account.provider_status not in APPLYING: fail(409, 'application_locked', 'Your application is being checked, or already approved. Contact SevaSutra to change it.')
    suggested = db.scalar(select(m.Service.id).where(m.Service.proposed_by == account.id, m.Service.proposal == 'pending').limit(1))
    if not data.service_ids and not suggested: fail(422, 'services_required', 'Choose the services you offer, or suggest your own.')
    if data.service_ids and not active(db, m.Service, account.company_id, data.service_ids): fail(422, 'services_required', 'Choose services SevaSutra offers.')
    if not active(db, m.City, account.company_id, data.city_ids): fail(422, 'cities_required', 'Choose the places you serve from the list, or suggest a missing one.')
    if account.country == 'IN' and not account.city_id: fail(422, 'native_place_required', 'Set your native place in your account details first.')
    if account.country != 'IN': fail(422, 'provider_in_india', 'Providers must live in India, in a city SevaSutra serves. Update your address first.')
    if account.holder == 'individual' and data.pan[3] != 'P': fail(422, 'pan_not_personal', "This PAN belongs to a business or trust. Use your own PAN, or register the business.")
    before = account_out(db, account)
    account.pan_encrypted, account.pan_last4 = cipher().encrypt(data.pan.encode()), data.pan[-4:]
    account.service_ids, account.city_ids = sorted({str(x) for x in data.service_ids}), sorted({str(x) for x in data.city_ids})
    account.experience, account.qualification = data.experience, data.qualification
    missing = documents_ready(db, account)
    if missing: fail(422, 'documents_missing', missing)
    if account.service_ids and set(db.scalars(select(m.Service.category).where(m.Service.id.in_([uuid.UUID(x) for x in account.service_ids])))) & set(RITUAL) and len(data.qualification) < 20:
        fail(422, 'qualification_required', 'Describe your training as a priest and the temples or families you serve (at least 20 characters).')
    account.provider_status, account.submitted_at, account.review_note = 'pending', utcnow(), ''
    account.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.account.applied', 'reclaim_accounts', account.id, before, account_out(db, account))
    db.commit()
    run_gst_check(db, account.id, request.state.request_id)
    return my_account(user, db)


@router.put('/portal/notifications')
def notifications(data: Notifications, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """How the account hears about new requests, responses and choices. WhatsApp only with this explicit opt-in."""
    member, account = usable(db, user, owner=True)
    before = {'email': account.notify_email, 'whatsapp': account.notify_whatsapp}
    account.notify_email, account.notify_whatsapp = data.email, data.whatsapp; account.version += 1
    audit(db, user, request.state.request_id, 'reclaim.account.notifications', 'reclaim_accounts', account.id, before, data.model_dump()); db.commit()
    return my_account(user, db)


@router.put('/portal/offer')
def change_offer(data: Offer, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """An approved provider changes what they offer. Removing anything, adding cities, and adding services in a group they are already
    approved in take effect at once; services in a new group wait for a staff check while everything else keeps working."""
    member, account = provider(db, user, owner=True)
    c.lock(db, user); db.refresh(account, with_for_update=True); check_version(account, data.version)
    services = active(db, m.Service, account.company_id, data.service_ids)
    if not services: fail(422, 'services_required', 'Choose services SevaSutra offers.')
    if not active(db, m.City, account.company_id, data.city_ids): fail(422, 'cities_required', 'Choose the places you serve from the list, or suggest a missing one.')
    current = set(account.service_ids or [])
    approved_groups = set(db.scalars(select(m.Service.category).where(m.Service.id.in_([uuid.UUID(x) for x in current])))) if current else set()
    keep, later = [], []
    for s in services:
        (keep if str(s.id) in current or s.category in approved_groups else later).append(s)
    if not keep: fail(422, 'keep_one', 'Keep at least one service you are already approved for, or ask SevaSutra to change your approval.')
    kinds = set(db.scalars(select(m.Document.kind).where(m.Document.account_id == account.id)))
    if any(s.category in RITUAL for s in later) and 'qualification' not in kinds:
        fail(422, 'documents_missing', "Upload proof of your training as a priest first (a certificate, or a letter from the temple or pathshala).")
    if any(s.category == FAMILY for s in later) and 'police' not in kinds: fail(422, 'documents_missing', POLICE_HELP)
    before = account_out(db, account)
    account.service_ids = sorted(str(s.id) for s in keep)
    account.requested_service_ids = sorted(str(s.id) for s in later)
    account.city_ids = sorted({str(x) for x in data.city_ids})
    account.version += 1; db.flush()
    audit(db, user, request.state.request_id, 'reclaim.account.offer_changed', 'reclaim_accounts', account.id, before, account_out(db, account))
    db.commit()
    return my_account(user, db)


@router.post('/portal/documents')
async def upload(request: Request, kind: Literal['selfie', 'pan', 'id_proof', 'qualification', 'police', 'other'] = Query(), file: UploadFile = File(),
                 user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user, owner=True)
    old_selfies = list(db.scalars(select(m.Document).where(m.Document.account_id == account.id, m.Document.kind == 'selfie'))) if kind == 'selfie' else []
    if kind == 'selfie':
        if old_selfies and account.provider_status not in APPLYING: fail(409, 'application_locked', 'Your photo cannot change while your application is checked or approved.')
    elif not (account.provider_status in APPLYING or (account.provider_status == 'approved' and kind in ('qualification', 'police', 'other'))):
        fail(409, 'application_locked', 'Documents cannot change while your application is checked or approved.')
    if kind != 'selfie' and db.scalar(select(func.count()).select_from(m.Document).where(m.Document.account_id == account.id)) >= 9:
        fail(409, 'document_limit', 'Keep at most 8 documents. Remove one first.')
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024: fail(413, 'document_size', 'Each document must be at most 5 MB.')
    if content.startswith(b'%PDF-') and kind != 'selfie': content_type = 'application/pdf'
    else:
        try: content, content_type = checked_image(content)
        except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError):
            fail(422, 'document_type', 'Use a photo from your camera.' if kind == 'selfie' else 'Upload a PDF or a photo (JPEG, PNG, HEIC, GIF, WebP or BMP).')
    c.lock(db, user)
    for old in old_selfies: db.delete(old)                     # one live photo; a new one replaces it
    row = m.Document(company_id=account.company_id, account_id=account.id, kind=kind, filename=f'{kind}-{uuid.uuid4().hex[:8]}{DOCUMENT_TYPES[content_type]}',
                     content_type=content_type, size=len(content), encrypted=cipher().encrypt(content), uploaded_by=user.id)
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.document.added', 'reclaim_accounts', account.id, None, document_out(row))
    db.commit()
    return c.encode(document_out(row))


def checked_image(content):
    """(bytes, type) for a real image. iPhone HEIC photos are converted to JPEG, which every browser can show."""
    with Image.open(io.BytesIO(content)) as image:
        if image.width * image.height > 40_000_000: raise ValueError('too large')
        if image.format in ('HEIF', 'HEIC'):
            out = io.BytesIO(); image.convert('RGB').save(out, 'JPEG', quality=90)
            return out.getvalue(), 'image/jpeg'
        if image.format not in IMAGE_FORMATS: raise ValueError('not allowed')
        content_type = IMAGE_FORMATS[image.format]; image.verify()
    return content, content_type


@router.delete('/portal/documents/{ident}')
def remove_document(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user, owner=True)
    if account.provider_status not in APPLYING: fail(409, 'application_locked', 'Documents cannot change while your application is checked or approved.')
    row = db.scalar(select(m.Document).where(m.Document.id == ident, m.Document.account_id == account.id))
    if not row: fail(404, 'record_not_found', 'This document does not exist.')
    audit(db, user, request.state.request_id, 'reclaim.document.removed', 'reclaim_accounts', account.id, document_out(row), None)
    db.delete(row); db.commit()
    return {'ok': True}


@router.get('/portal/documents/{ident}')
def own_document(ident: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user, owner=True)
    row = db.scalar(select(m.Document).where(m.Document.id == ident, m.Document.account_id == account.id))
    if not row: fail(404, 'record_not_found', 'This document does not exist.')
    return Response(cipher().decrypt(row.encrypted), media_type=row.content_type, headers={'Content-Disposition': f'attachment; filename="{row.filename}"', 'Cache-Control': 'no-store'})


@router.get('/portal/team')
def team(user: User = Depends(portal), db: Session = Depends(get_db)):
    _, account = provider(db, user, owner=True)
    rows = db.scalars(select(m.Member).where(m.Member.account_id == account.id, m.Member.status.in_(('active', 'invited', 'removed'))).order_by(m.Member.role.desc(), m.Member.created_at))
    return c.encode({'limit': TEAM_LIMIT, 'used': team_used(db, account.id), 'members': [member_out(x) for x in rows]})


@router.post('/portal/team')
def invite(data: Invite, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    _, account = provider(db, user, owner=True)
    db.refresh(account, with_for_update=True)          # one invitation at a time per account, so the limit holds
    if team_used(db, account.id) >= TEAM_LIMIT: fail(409, 'team_full', f'You can have up to {TEAM_LIMIT} team members. Remove someone or cancel an invitation first.')
    email = str(data.email).lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)): fail(409, 'email_in_use', 'This email already has a sign-in. Use a different email.')
    if db.scalar(select(m.Member.id).where(m.Member.account_id == account.id, func.lower(m.Member.email) == email, m.Member.status == 'invited', m.Member.invite_expires_at > utcnow())):
        fail(409, 'already_invited', 'This person already has an open invitation.')
    token = secrets.token_urlsafe(32)
    row = m.Member(company_id=account.company_id, account_id=account.id, email=email, full_name=data.full_name, role='member', status='invited',
                   invite_token_hash=hash_token(token), invite_expires_at=utcnow() + timedelta(days=INVITE_DAYS), invited_by=user.id)
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.member.invited', 'reclaim_accounts', account.id, None, member_out(row))
    db.commit()
    return c.encode({**member_out(row), 'invite_path': f'/reclaim-join/{token}'})   # shown once; only its hash is kept


@router.delete('/portal/team/{ident}')
def remove(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    _, account = provider(db, user, owner=True)
    row = db.scalar(select(m.Member).where(m.Member.id == ident, m.Member.account_id == account.id).with_for_update())
    if not row or row.role == 'owner' or row.status not in ('invited', 'active'): fail(404, 'record_not_found', 'This team member does not exist.')
    before = member_out(row)
    if row.status == 'active': row.status = 'removed'; end_access(db, row.user_id)
    else: row.status = 'cancelled'
    row.invite_token_hash, row.ended_at = None, utcnow()
    audit(db, user, request.state.request_id, 'reclaim.member.removed', 'reclaim_accounts', account.id, before, member_out(row))
    db.commit()
    return {'ok': True}


# ---------- staff: accounts, provider applications, subscriptions ----------

STAFF_TABS = {'pending': or_(m.Account.provider_status == 'pending', func.jsonb_array_length(m.Account.requested_service_ids) > 0), 'returned': m.Account.provider_status == 'returned',
              'approved': m.Account.provider_status == 'approved', 'rejected': m.Account.provider_status == 'rejected',
              'suspended': m.Account.status == 'suspended', 'all': None}


@router.get('/admin/accounts')
def accounts(status: str = Query(default='pending', pattern='^(pending|returned|approved|rejected|suspended|all)$'), holder: str = Query(default='', pattern='^(|individual|business)$'),
             q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    mine = m.Account.company_id == user.company_id
    counts = {key: db.scalar(select(func.count()).select_from(m.Account).where(mine, *(() if rule is None else (rule,)))) for key, rule in STAFF_TABS.items()}
    base = select(m.Account).where(mine, *(() if STAFF_TABS[status] is None else (STAFF_TABS[status],)))
    if holder: base = base.where(m.Account.holder == holder)
    if q: base = base.where(or_(*(col.icontains(q, autoescape=True) for col in (m.Account.legal_name, m.Account.trade_name, m.Account.gstin, m.Account.code, m.Account.email, m.Account.phone))))
    rows = db.scalars(base.order_by(m.Account.submitted_at, m.Account.id).offset((page - 1) * 25).limit(25))
    cities = PlaceNames(db)
    return c.encode({'items': [{**{k: getattr(a, k) for k in ('id', 'code', 'holder', 'status', 'provider_status', 'legal_name', 'trade_name', 'gstin', 'submitted_at')},
                                'city': cities.get(a.city_id, '')} for a in rows],
                     'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 25, 'counts': counts})


def provider_reviews(db, account_id):
    from .profiles import provider_reviews as reviews
    return reviews(db, account_id)


def suggestions_out(db, a):
    from .profiles import suggestions_out as out
    return out(db, a)


def rating_of(db, account_id):
    from .profiles import rating_of as rating
    return rating(db, account_id)


@router.get('/admin/accounts/{ident}')
def account(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    a = company_record(db, m.Account, ident, user.company_id)
    members = db.scalars(select(m.Member).where(m.Member.account_id == a.id, m.Member.status != 'cancelled').order_by(m.Member.role.desc(), m.Member.created_at))
    events = db.execute(select(AuditEvent.action, AuditEvent.created_at, User.full_name, AuditEvent.after_data).outerjoin(User, User.id == AuditEvent.actor_id)
                        .where(AuditEvent.company_id == user.company_id, AuditEvent.entity_type == 'reclaim_accounts', AuditEvent.entity_id == str(a.id)).order_by(AuditEvent.created_at))
    history = [{'action': x.action.removeprefix('reclaim.'), 'at': x.created_at, 'by': x.full_name or '',
                'note': (x.after_data or {}).get('review_note' if 'decision' in x.action else 'problem', '') if ('decision' in x.action or 'gst_checked' in x.action) else ''} for x in events]
    docs = db.scalars(select(m.Document).where(m.Document.account_id == a.id).order_by(m.Document.created_at))
    subs = db.scalars(select(m.Subscription).where(m.Subscription.account_id == a.id).order_by(m.Subscription.starts_on.desc()))
    grants = permission_codes(user)
    return c.encode({**account_out(db, a, staff=True), 'members': [member_out(x) for x in members], 'history': history, 'documents': [document_out(d) for d in docs],
                     'subscriptions': [{k: getattr(s, k) for k in ('id', 'starts_on', 'ends_on', 'amount', 'reference', 'status', 'created_at')} for s in subs],
                     'subscription_fee': db.get(m.Settings, a.company_id).subscription_fee, 'can_review': 'reclaim.review' in grants,
                     'can_record_payment': 'reclaim.finance' in grants or 'reclaim.manage' in grants,
                     'documents_missing': documents_ready(db, a) if a.provider_status == 'pending' else None,
                     'reviews': provider_reviews(db, a.id), 'suggestions': suggestions_out(db, a), 'rating': rating_of(db, a.id)})


@router.get('/admin/accounts/{ident}/pan')
def reveal_pan(ident: uuid.UUID, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """The full PAN, for a reviewer to check it. Every look is recorded."""
    a = company_record(db, m.Account, ident, user.company_id)
    if not a.pan_encrypted: fail(404, 'record_not_found', 'No PAN was given.')
    audit(db, user, request.state.request_id, 'reclaim.account.pan_viewed', 'reclaim_accounts', a.id); db.commit()
    return {'pan': cipher().decrypt(a.pan_encrypted).decode()}


@router.get('/admin/accounts/{ident}/documents/{doc_id}')
def staff_document(ident: uuid.UUID, doc_id: uuid.UUID, request: Request, user: User = Depends(view), db: Session = Depends(get_db)):
    a = company_record(db, m.Account, ident, user.company_id)
    row = db.scalar(select(m.Document).where(m.Document.id == doc_id, m.Document.account_id == a.id))
    if not row: fail(404, 'record_not_found', 'This document does not exist.')
    audit(db, user, request.state.request_id, 'reclaim.document.viewed', 'reclaim_accounts', a.id, None, {'document': row.filename}); db.commit()
    return Response(cipher().decrypt(row.encrypted), media_type=row.content_type, headers={'Content-Disposition': f'attachment; filename="{row.filename}"', 'Cache-Control': 'no-store'})


MOVES = {'approve': ('provider_status', ('pending',), 'approved'), 'return': ('provider_status', ('pending',), 'returned'),
         'reject': ('provider_status', ('pending', 'returned'), 'rejected'), 'suspend': ('status', ('active',), 'suspended'), 'reinstate': ('status', ('suspended',), 'active')}


@router.post('/admin/accounts/{ident}/decision')
def decide(ident: uuid.UUID, data: Decision, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """approve, return or reject a provider application; suspend or reinstate the whole account."""
    c.lock(db, user)
    a = company_record(db, m.Account, ident, user.company_id, lock=True); check_version(a, data.version)
    field, sources, target = MOVES[data.action]
    if getattr(a, field) not in sources: fail(409, 'invalid_status', 'This decision does not apply at this stage.')
    if data.action == 'approve':
        missing = documents_ready(db, a)
        if missing: fail(409, 'documents_missing', f'The application is incomplete: {missing}')
        if a.gstin and not data.gst_confirmed and a.gst_outcome != 'verified': fail(422, 'gst_not_confirmed', 'Check the GSTIN on the GST portal and confirm it before approving.')
        if a.gstin and a.gst_outcome != 'verified': a.gst_confirmed_by, a.gst_confirmed_at = user.id, utcnow()
        family = family_in(db, a.service_ids)
        if family and not data.police_confirmed: fail(422, 'police_not_confirmed', POLICE_CONFIRM)
    before = account_out(db, a, staff=True)
    setattr(a, field, target); a.review_note, a.reviewed_by, a.reviewed_at = data.note, user.id, utcnow()
    a.version += 1; db.flush()
    if data.action == 'approve':
        apply_offer(db, a, user, request.state.request_id); a.qualification_checked_at = utcnow()   # checked against the proof
        if family: a.police_checked_at = utcnow()
    audit(db, user, request.state.request_id, f'reclaim.account.decision.{data.action}', 'reclaim_accounts', a.id, before, account_out(db, a, staff=True))
    db.commit()
    return account(a.id, user, db)


@router.post('/admin/accounts/{ident}/requested-services')
def decide_additions(ident: uuid.UUID, data: Additions, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """Approve or decline the services an approved provider asked to add."""
    c.lock(db, user)
    a = company_record(db, m.Account, ident, user.company_id, lock=True); check_version(a, data.version)
    if not a.requested_service_ids: fail(409, 'nothing_requested', 'No services are waiting to be added.')
    before = account_out(db, a, staff=True)
    if data.action == 'approve':
        services = list(db.scalars(select(m.Service).where(m.Service.id.in_([uuid.UUID(x) for x in a.requested_service_ids]))))
        kinds = set(db.scalars(select(m.Document.kind).where(m.Document.account_id == a.id)))
        if any(s.category in RITUAL for s in services) and 'qualification' not in kinds: fail(409, 'documents_missing', 'A proof of training as a priest is needed first.')
        if any(s.category == FAMILY for s in services) and not a.police_checked_at:
            if 'police' not in kinds: fail(409, 'documents_missing', 'A police verification certificate is needed first.')
            if not data.police_confirmed: fail(422, 'police_not_confirmed', POLICE_CONFIRM)
            a.police_checked_at = utcnow()
        a.service_ids = sorted(set(a.service_ids or []) | set(a.requested_service_ids))
    a.requested_service_ids, a.review_note, a.reviewed_by, a.reviewed_at = [], data.note, user.id, utcnow()
    a.version += 1; db.flush()
    audit(db, user, request.state.request_id, f'reclaim.account.decision.services_{data.action}', 'reclaim_accounts', a.id, before, account_out(db, a, staff=True))
    db.commit()
    return account(a.id, user, db)


@router.post('/admin/accounts/{ident}/police-checked')
def police_checked(ident: uuid.UUID, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """A reviewer checked an approved provider's police verification: family care requests are shown to them from now on."""
    c.lock(db, user)
    a = company_record(db, m.Account, ident, user.company_id, lock=True)
    if a.provider_status != 'approved': fail(409, 'provider_not_approved', 'Approve the application instead; that checks the police verification too.')
    if not db.scalar(select(m.Document.id).where(m.Document.account_id == a.id, m.Document.kind == 'police').limit(1)):
        fail(409, 'documents_missing', 'They have not uploaded a police verification certificate yet.')
    a.police_checked_at = utcnow(); a.version += 1
    audit(db, user, request.state.request_id, 'reclaim.account.police_checked', 'reclaim_accounts', a.id, None, {'police_checked_at': a.police_checked_at.isoformat()})
    db.commit()
    return account(a.id, user, db)


@router.post('/admin/accounts/{ident}/subscriptions')
def record_subscription(ident: uuid.UUID, data: Payment, request: Request, user: User = Depends(require_permission('reclaim.view')), db: Session = Depends(get_db)):
    """Record a provider's subscription payment (until a payment partner takes payments in the portal). Extends any paid period."""
    if not {'reclaim.finance', 'reclaim.manage'} & permission_codes(user): fail(403, 'permission_denied', 'RECLAIM Finance or a RECLAIM Manager records payments.')
    c.lock(db, user)
    a = company_record(db, m.Account, ident, user.company_id, lock=True)
    if a.provider_status != 'approved': fail(409, 'provider_not_approved', 'Only approved providers subscribe.')
    last = db.scalar(select(func.max(m.Subscription.ends_on)).where(m.Subscription.account_id == a.id, m.Subscription.status == 'active'))
    start = max(date.today(), last + timedelta(days=1)) if last else date.today()
    fee = db.get(m.Settings, a.company_id).subscription_fee
    row = m.Subscription(company_id=a.company_id, account_id=a.id, starts_on=start, ends_on=month_after(start, data.months), amount=Decimal(fee) * data.months,
                         reference=data.reference, recorded_by=user.id, status='active')
    db.add(row); db.flush()
    audit(db, user, request.state.request_id, 'reclaim.subscription.recorded', 'reclaim_accounts', a.id, None,
          {'from': row.starts_on, 'to': row.ends_on, 'amount': row.amount, 'reference': row.reference})
    db.commit()
    return account(a.id, user, db)


@router.post('/admin/accounts/{ident}/members/{member_id}/reset-link')
def reset_link(ident: uuid.UUID, member_id: uuid.UUID, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """A one-time password link for someone in this account, for staff to pass on. Shown once."""
    from app.services.password_reset import issue, link
    a = company_record(db, m.Account, ident, user.company_id)
    row = db.scalar(select(m.Member).where(m.Member.id == member_id, m.Member.account_id == a.id, m.Member.status == 'active'))
    if not row: fail(404, 'record_not_found', 'This person is not an active member of the account.')
    person = db.get(User, row.user_id); token = issue(db, person, created_by=user.id)
    audit(db, user, request.state.request_id, 'reclaim.member.reset_link', 'reclaim_accounts', a.id, None, {'member': row.full_name, 'email': row.email})
    db.commit()
    return {'url': link(token, person), 'email': row.email, 'expires_minutes': get_settings().password_reset_minutes}


@router.post('/admin/accounts/{ident}/gst-check')
def recheck_gst(ident: uuid.UUID, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    """Run the automatic GST check again, for example after Cashfree was unavailable or the business was corrected."""
    a = company_record(db, m.Account, ident, user.company_id)
    if not a.gstin: fail(409, 'no_gstin', 'This account has no GSTIN.')
    run_gst_check(db, a.id, request.state.request_id, actor=user)
    return account(a.id, user, db)
