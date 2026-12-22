"""Places one at a time (view, add, edit), the places list and its download, and keeping mailers and calling lists clean:
the do-not-contact list (unsubscribes, bounces, complaints, DND numbers), email address checks and a check for any mailing list.

India has no national do-not-email register, so the do-not-contact list is our own: every unsubscribe link, bounce report and
complaint goes into it, and every mailer list is checked against it. For phones, the national DND register (NCPR) can only be
checked through a DLT-registered telemarketer; upload the numbers their scrub marks as DND here so calling lists skip them."""
import hashlib
import hmac
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from . import models as m
from .routes import EMAIL, emails, phones, source_of, view, website
from .star_hotels import REGISTERED

router = APIRouter(prefix='/api/v1/market-data', tags=['Market data'])
public = APIRouter(prefix='/api/v1/public', tags=['Public'])

REASONS = ('unsubscribed', 'bounced', 'complaint', 'dnd', 'manual')
REASON_NAMES = {'unsubscribed': 'Unsubscribed', 'bounced': 'Bounced', 'complaint': 'Complained', 'dnd': 'DND (NCPR)', 'manual': 'Do not contact'}
BAD_EMAIL = ('invalid', 'no_mail_server')
EXPORT_LIMIT = 200_000
SORTS = {'name': 'name', 'kind': 'kind', 'stars': 'star_rank', 'city': 'city', 'locality': 'locality', 'pincode': 'pincode', 'cost_for_two': 'cost_for_two', 'updated_at': 'updated_at'}


# ---------------------------------------------------------------- contact values
def email_key(value: str) -> str | None:
    s = (value or '').strip().lower()
    return s if EMAIL.fullmatch(s) and len(s) <= 200 else None


def phone_key(value: str) -> str | None:
    """The comparable form of a phone number: its last 10 digits (an Indian mobile or STD number without 0 or +91)."""
    digits = re.sub(r'\D', '', value or '')
    return digits[-10:] if len(digits) >= 10 else None


def split(value: str) -> list[str]:
    return [p.strip() for p in (value or '').split(',') if p.strip()]


def blocked_in(db: Session, company_id: uuid.UUID, channel: str, keys: set[str]) -> dict[str, str]:
    if not keys:
        return {}
    B = m.ContactBlock
    return dict(db.execute(select(B.value, B.reason).where(B.company_id == company_id, B.channel == channel, B.value.in_(keys))).all())


def all_blocked(db: Session, company_id: uuid.UUID, channel: str) -> dict[str, str]:
    B = m.ContactBlock
    return dict(db.execute(select(B.value, B.reason).where(B.company_id == company_id, B.channel == channel)).all())


def unsubscribe_token(company_id: uuid.UUID, email: str) -> str:
    return hmac.new(get_settings().jwt_secret.encode(), f'unsubscribe:{company_id}:{email}'.encode(), hashlib.sha256).hexdigest()[:32]


def unsubscribe_url(company_id: uuid.UUID, email: str) -> str:
    query = urlencode({'c': str(company_id), 'e': email, 't': unsubscribe_token(company_id, email)})
    return f"{get_settings().frontend_base_url.rstrip('/')}/unsubscribe?{query}"


# ---------------------------------------------------------------- email address checks
def domain_accepts_mail(domain: str) -> bool | None:
    """True when the domain has a mail server (MX, or an address record as the standard fallback), False when it cannot take mail,
    None when DNS did not answer in time (left unchecked, to try again later)."""
    import dns.exception
    import dns.resolver
    resolver = dns.resolver.Resolver()
    resolver.timeout, resolver.lifetime = 3, 6
    try:
        answers = resolver.resolve(domain, 'MX')
        return any(str(r.exchange).rstrip('.') not in ('', 'localhost') for r in answers)   # a null MX ('.') means no mail
    except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        return False
    except dns.resolver.NoAnswer:
        try:
            resolver.resolve(domain, 'A')
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            return False
        except dns.exception.DNSException:
            return None
    except dns.exception.DNSException:
        return None


def check_domains(domains: set[str]) -> dict[str, bool | None]:
    with ThreadPoolExecutor(max_workers=32) as pool:
        return dict(zip(domains, pool.map(domain_accepts_mail, domains)))


def email_verdict(address: str, domains: dict[str, bool | None]) -> str:
    key = email_key(address)
    if not key:
        return 'invalid'
    ok = domains.get(key.rsplit('@', 1)[1])
    return 'valid' if ok else 'no_mail_server' if ok is False else ''


# ---------------------------------------------------------------- places list and download
def place_filters(user: User, city: str, q: str, contact: str, stars: str = '', deleted: bool = False) -> list:
    """Conditions shared by the places list and its download (the type is added separately so the list can count each type).
    Deleted (archived) places are left out unless deleted=True, which lists only them."""
    O = m.MarketOutlet
    where = [O.company_id == user.company_id, O.is_active.is_(not deleted)]
    if city:
        where.append(O.city == city)
    if q.strip():
        s = q.strip()
        like = '%' + s.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where.append(O.pincode == s if s.isdigit() and len(s) == 6 else or_(O.name.ilike(like), O.locality.ilike(like), O.cuisines.ilike(like)))
    if contact == 'phone':
        where.append(O.phone != '')
    elif contact == 'email':
        where.append(O.email != '')
    elif contact == 'any':
        where.append(or_(O.phone != '', O.email != ''))
    elif contact == 'mailable':   # an email that is not known to be bad (blocked addresses are removed when the list is built)
        where.append(O.email != '')
        where.append(O.email_status.not_in(BAD_EMAIL))
    if stars == 'classified':   # any official classification, including B&B and heritage
        where.append(O.star_class != '')
        where.append(~O.star_class.startswith(REGISTERED))
    elif stars == 'registered':   # registered with the Ministry of Tourism (NIDHI directory) but not classified
        where.append(O.star_class.startswith(REGISTERED))
    elif stars.endswith('+'):
        where.append(O.star_rank >= int(stars[0]))
    elif stars:
        where.append(O.star_rank == int(stars))
    return where


def place_row(o: m.MarketOutlet) -> dict[str, Any]:
    return {'id': o.id, 'name': o.name, 'kind': o.kind or 'other', 'cuisines': o.cuisines, 'diet': o.diet, 'locality': o.locality, 'city': o.city,
            'state': o.state, 'pincode': o.pincode, 'address': o.address, 'latitude': o.latitude, 'longitude': o.longitude, 'hours': o.hours,
            'cost_for_two': o.cost_for_two, 'price_band': o.price_band, 'url': o.url, 'phone': o.phone, 'email': o.email, 'website': o.website,
            'email_status': o.email_status, 'source': source_of(o.source_id) if not o.source_id.startswith('MAN-') else 'Added by hand',
            'edited': o.manual_edit, 'contacts_from': o.contacts_from, 'star_class': o.star_class, 'star_rank': o.star_rank}


def with_blocks(db: Session, company_id: uuid.UUID, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark each email and phone that is on the do-not-contact list."""
    em = blocked_in(db, company_id, 'email', {k for r in rows for e in split(r['email']) if (k := email_key(e))})
    ph = blocked_in(db, company_id, 'phone', {k for r in rows for p in split(r['phone']) if (k := phone_key(p))})
    for r in rows:
        r['blocked'] = {**{e: em[k] for e in split(r['email']) if (k := email_key(e)) in em}, **{p: ph[k] for p in split(r['phone']) if (k := phone_key(p)) in ph}}
    return rows


def order(sort: str, direction: str):
    O = m.MarketOutlet
    col = getattr(O, SORTS.get(sort, 'city'))
    first = col.desc().nulls_last() if direction == 'desc' else col.asc().nulls_last()
    return [first, O.city, O.locality, O.name, O.id] if sort in SORTS else [O.city, O.locality, O.name, O.id]


@router.get('/outlets')
def list_outlets(city: str = Query('', max_length=100), kind: str = Query('', max_length=50), q: str = Query('', max_length=100),
                 contact: str = Query('', pattern='^(|phone|email|any|mailable)$'), sort: str = Query('', pattern='^(|name|kind|stars|city|locality|pincode|cost_for_two|updated_at)$'),
                 stars: str = Query('', pattern='^(|classified|registered|[1-5]|[1-5]\\+)$'), deleted: bool = False,
                 direction: str = Query('asc', pattern='^(asc|desc)$'), page: int = Query(1, ge=1, le=100000), size: int = Query(50, ge=1, le=200),
                 user: User = Depends(view), db: Session = Depends(get_db)):
    """Every restaurant, hotel and other place in the market data, filtered by city, type, contact details and a search on name, locality,
    cuisine or pincode, sorted by any column."""
    O = m.MarketOutlet
    base = place_filters(user, city, q, contact, stars, deleted)
    kinds = [{'kind': k or 'other', 'count': n} for k, n in db.execute(select(O.kind, func.count()).where(*base).group_by(O.kind).order_by(func.count().desc()))]
    where = base + ([O.kind == ('' if kind == 'other' else kind)] if kind else [])
    total = db.scalar(select(func.count()).select_from(O).where(*where))
    items = db.scalars(select(O).where(*where).order_by(*order(sort, direction)).offset((page - 1) * size).limit(size)).all()
    return {'total': total, 'page': page, 'size': size, 'kinds': kinds, 'items': with_blocks(db, user.company_id, [place_row(o) for o in items])}


@router.get('/outlets/export.csv')
def export_outlets(city: str = Query('', max_length=100), kind: str = Query('', max_length=50), q: str = Query('', max_length=100),
                   contact: str = Query('', pattern='^(|phone|email|any|mailable)$'), purpose: str = Query('', pattern='^(|mailer|calling)$'),
                   stars: str = Query('', pattern='^(|classified|registered|[1-5]|[1-5]\\+)$'), 
                   user: User = Depends(view), db: Session = Depends(get_db)):
    """The filtered places as a CSV, up to 200,000 rows, with each record's source.
    purpose=mailer keeps only places with an email that may be mailed (not on the do-not-contact list, not known to bounce) and adds a
    personal unsubscribe link for each; purpose=calling keeps only phone numbers not on the do-not-contact list (DND included).
    Without a purpose, blocked emails and phones are still left out, so no download carries an address that must not be contacted."""
    O = m.MarketOutlet
    where = place_filters(user, city, q, 'mailable' if purpose == 'mailer' else 'phone' if purpose == 'calling' else contact, stars)
    where += [O.kind == ('' if kind == 'other' else kind)] if kind else []
    blocked_email, blocked_phone = all_blocked(db, user.company_id, 'email'), all_blocked(db, user.company_id, 'phone')
    company = user.company_id
    cols = ['name', 'kind', 'star_class', 'phone', 'email', 'website', 'address', 'locality', 'city', 'state', 'pincode', 'latitude', 'longitude', 'cuisines', 'cost_for_two', 'url', 'source']
    if purpose == 'mailer':
        cols.append('unsubscribe_url')

    def cell(v: object) -> str:
        t = '' if v is None else str(v)
        t = "'" + t if t[:1] in ('=', '+', '-', '@', '\t', '\r') and not re.match(r'^\+?[0-9][0-9 ,+]*$', t) else t   # no spreadsheet formulas; phone numbers stay as they are
        return '"' + t.replace('"', '""') + '"' if any(ch in t for ch in ',"\n\r') else t

    def lines():
        yield '﻿' + ','.join(cols) + '\r\n'
        for o in db.execute(select(O).where(*where).order_by(O.city, O.locality, O.name, O.id).limit(EXPORT_LIMIT).execution_options(yield_per=2000)).scalars():
            r = place_row(o)
            mails = [e for e in split(o.email) if (k := email_key(e)) and k not in blocked_email]
            calls = [p for p in split(o.phone) if (k := phone_key(p)) is None or k not in blocked_phone]
            if purpose == 'mailer' and not mails or purpose == 'calling' and not calls:
                continue
            r['email'] = ', '.join(mails[:1] if purpose == 'mailer' else mails)
            r['phone'] = ', '.join(calls)
            if purpose == 'mailer':
                r['unsubscribe_url'] = unsubscribe_url(company, email_key(mails[0]))
            yield ','.join(cell(r[c]) for c in cols) + '\r\n'
    name = re.sub(r'[^a-z0-9]+', '-', f"places {city or 'all'} {kind} {purpose or contact}".lower()).strip('-')
    return StreamingResponse(lines(), media_type='text/csv; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{name}.csv"'})


# ---------------------------------------------------------------- one place
class PlaceInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=250)
    kind: str = Field(default='restaurant', max_length=50, pattern=r'^[a-z][a-z-]*$')
    cuisines: str = Field(default='', max_length=2000)
    diet: str = Field(default='', max_length=100)
    locality: str = Field(default='', max_length=150)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(default='', max_length=100)
    pincode: str = Field(default='', pattern=r'^(|[1-9][0-9]{5})$')
    address: str = Field(default='', max_length=2000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    hours: str = Field(default='', max_length=300)
    cost_for_two: int | None = Field(default=None, ge=0, le=10_000_000)
    price_band: int | None = Field(default=None, ge=0, le=9)
    phone: str = Field(default='', max_length=200)
    email: str = Field(default='', max_length=300)
    website: str = Field(default='', max_length=500)

    @field_validator('email')
    @classmethod
    def valid_emails(cls, v: str) -> str:
        bad = [e for e in split(v) if not email_key(e)]
        if bad:
            raise ValueError(f'Not an email address: {bad[0]}')
        return ', '.join(dict.fromkeys(e.lower() for e in split(v)))[:200]

    @field_validator('phone')
    @classmethod
    def valid_phones(cls, v: str) -> str:
        cleaned = phones(v)
        if v.strip() and not cleaned:
            raise ValueError('Enter phone numbers with at least 7 digits, separated by commas.')
        return cleaned

    @field_validator('website')
    @classmethod
    def valid_site(cls, v: str) -> str:
        if v and not website(v):
            raise ValueError('Enter the website as a full address starting with https://')
        return website(v)


def one(db: Session, user: User, outlet_id: uuid.UUID) -> m.MarketOutlet:
    o = db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.company_id == user.company_id, m.MarketOutlet.id == outlet_id))
    if not o:
        fail(404, 'place_missing', 'Place not found.')
    return o


def full(db: Session, user: User, o: m.MarketOutlet) -> dict[str, Any]:
    r = with_blocks(db, user.company_id, [place_row(o)])[0]
    return {**r, 'is_active': o.is_active, 'menu_items': o.menu_items, 'source_id': o.source_id, 'pincode_source': o.pincode_source, 'pincode_confidence': o.pincode_confidence,
            'email_checked_at': o.email_checked_at, 'created_at': o.created_at, 'updated_at': o.updated_at}


def apply(o: m.MarketOutlet, data: PlaceInput) -> None:
    values = data.model_dump()
    if values['email'] != o.email:
        o.email_status, o.email_checked_at = '', None
    if values['pincode'] != (o.pincode or ''):
        o.pincode_source, o.pincode_confidence = ('file' if values['pincode'] else ''), None   # typed in: as reliable as a pincode in a file
    values['pincode'] = values['pincode'] or None
    for k, v in values.items():
        setattr(o, k, v)
    o.manual_edit, o.updated_at = True, utcnow()


@router.get('/outlets/{outlet_id}')
def get_outlet(outlet_id: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    return full(db, user, one(db, user, outlet_id))


@router.post('/outlets', status_code=201)
def add_outlet(data: PlaceInput, user: User = Depends(view), db: Session = Depends(get_db)):
    """Add a place by hand. It is kept out of later file uploads' way."""
    o = m.MarketOutlet(company_id=user.company_id, source_id='MAN-' + uuid.uuid4().hex[:20], name=data.name, created_at=utcnow())
    apply(o, data)
    db.add(o)
    db.commit()
    return full(db, user, o)


@router.delete('/outlets/{outlet_id}')
def delete_outlet(outlet_id: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    """Delete a place from the lists. Places are archived, never erased: the change history keeps who did it and when, and Restore brings it back.
    It is also marked as edited by hand, so a later upload of the same source file does not bring it back."""
    o = one(db, user, outlet_id)
    o.is_active, o.manual_edit, o.updated_at = False, True, utcnow()
    db.commit()
    return full(db, user, o)


@router.post('/outlets/{outlet_id}/restore')
def restore_outlet(outlet_id: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    o = one(db, user, outlet_id)
    o.is_active, o.updated_at = True, utcnow()
    db.commit()
    return full(db, user, o)


@router.put('/outlets/{outlet_id}')
def edit_outlet(outlet_id: uuid.UUID, data: PlaceInput, user: User = Depends(view), db: Session = Depends(get_db)):
    """Correct a place. Edited places are not overwritten by later uploads of the same source file."""
    o = one(db, user, outlet_id)
    apply(o, data)
    db.commit()
    return full(db, user, o)


# ---------------------------------------------------------------- do-not-contact list
class BlockInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    values: list[str] = Field(min_length=1, max_length=5000)
    reason: Literal['unsubscribed', 'bounced', 'complaint', 'dnd', 'manual'] = 'manual'
    note: str = Field(default='', max_length=300)


def add_blocks(db: Session, user: User | None, company_id: uuid.UUID, values: list[str], reason: str, note: str, source: str) -> dict[str, Any]:
    rows, invalid = {}, []
    for raw in values:
        for part in re.split(r'[,;\s]+', raw.strip()) if '@' in raw else [raw]:
            if not part.strip():
                continue
            if '@' in part:
                key, channel = email_key(part), 'email'
            else:
                key, channel = phone_key(part), 'phone'
            if key:
                rows[(channel, key)] = {'id': uuid.uuid4(), 'company_id': company_id, 'channel': channel, 'value': key, 'reason': reason, 'note': note[:300],
                                        'source': source, 'created_by_id': user.id if user else None, 'created_at': utcnow()}
            else:
                invalid.append(part.strip()[:80])
    added = 0
    rows_list = list(rows.values())
    for at in range(0, len(rows_list), 1000):
        res = db.execute(insert(m.ContactBlock).values(rows_list[at:at + 1000]).on_conflict_do_nothing(constraint='uq_market_contact_block').returning(m.ContactBlock.id))
        added += len(res.all())
    db.commit()
    return {'added': added, 'already_listed': len(rows) - added, 'invalid': invalid[:50], 'invalid_count': len(invalid)}


@router.get('/contact-blocks')
def list_blocks(q: str = Query('', max_length=200), channel: str = Query('', pattern='^(|email|phone)$'), reason: str = Query('', pattern='^(|unsubscribed|bounced|complaint|dnd|manual)$'),
                page: int = Query(1, ge=1, le=100000), user: User = Depends(view), db: Session = Depends(get_db)):
    B = m.ContactBlock
    where = [B.company_id == user.company_id]
    if channel:
        where.append(B.channel == channel)
    if reason:
        where.append(B.reason == reason)
    if q.strip():
        s = q.strip().lower()
        where.append(B.value.contains(phone_key(s) if '@' not in s and phone_key(s) else s, autoescape=True))
    counts = dict(db.execute(select(B.reason, func.count()).where(B.company_id == user.company_id).group_by(B.reason)).all())
    total = db.scalar(select(func.count()).select_from(B).where(*where))
    rows = db.scalars(select(B).where(*where).order_by(B.created_at.desc(), B.value).offset((page - 1) * 50).limit(50)).all()
    return {'total': total, 'page': page, 'counts': {r: counts.get(r, 0) for r in REASONS},
            'items': [{'id': b.id, 'channel': b.channel, 'value': b.value, 'reason': b.reason, 'note': b.note, 'source': b.source, 'created_at': b.created_at} for b in rows]}


@router.post('/contact-blocks')
def block(data: BlockInput, user: User = Depends(view), db: Session = Depends(get_db)):
    """Add emails and phone numbers to the do-not-contact list."""
    return add_blocks(db, user, user.company_id, data.values, data.reason, data.note, 'page')


@router.post('/contact-blocks/import')
async def import_blocks(file: UploadFile = File(), reason: str = Form('manual', pattern='^(unsubscribed|bounced|complaint|dnd|manual)$'),
                        note: str = Form('', max_length=300), user: User = Depends(view), db: Session = Depends(get_db)):
    """Upload a CSV or text file of emails or phone numbers (an unsubscribe or bounce export from a mail tool, or a DLT scrub result of DND
    numbers). Every email address and 10-digit number found in the file is added."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        fail(413, 'file_too_large', 'Upload a file of 5 MB or less.')
    text = data.decode('utf-8-sig', errors='replace')
    found = EMAIL.findall(text) + re.findall(r'(?<![\w@.])(?:\+?91[\s-]?|0)?[6-9]\d{9}(?!\d)', text if reason == 'dnd' or not EMAIL.search(text) else '')
    if not found:
        fail(422, 'nothing_found', 'No email addresses or 10-digit phone numbers were found in the file.')
    return add_blocks(db, user, user.company_id, found, reason, note or file.filename or '', 'import')


@router.delete('/contact-blocks/{block_id}')
def unblock(block_id: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    res = db.execute(delete(m.ContactBlock).where(m.ContactBlock.company_id == user.company_id, m.ContactBlock.id == block_id))
    db.commit()
    if not res.rowcount:
        fail(404, 'block_missing', 'Entry not found.')
    return {'deleted': True}


# ---------------------------------------------------------------- email checks and mailing-list check
class CheckPlaces(BaseModel):
    model_config = ConfigDict(extra='forbid')
    city: str = Field(default='', max_length=100)
    recheck: bool = False


@router.post('/outlets/check-emails')
def check_outlet_emails(data: CheckPlaces, user: User = Depends(view), db: Session = Depends(get_db)):
    """Check the places' email addresses: well formed, and the domain has a mail server. Up to 50,000 at a time; run again for the rest."""
    O = m.MarketOutlet
    where = [O.company_id == user.company_id, O.is_active, O.email != '']
    if data.city:
        where.append(O.city == data.city)
    if not data.recheck:
        where.append(O.email_status == '')
    rows = db.execute(select(O.id, O.email).where(*where).limit(50_000)).all()
    domains = check_domains({k.rsplit('@', 1)[1] for _, e in rows for x in split(e) if (k := email_key(x))})
    counts = {'valid': 0, 'invalid': 0, 'no_mail_server': 0, 'not_answered': 0}
    now, changes = utcnow(), []
    for oid, e in rows:
        verdicts = [email_verdict(x, domains) for x in split(e)]
        status = 'valid' if 'valid' in verdicts else '' if '' in verdicts else 'no_mail_server' if 'no_mail_server' in verdicts else 'invalid'
        counts[status or 'not_answered'] += 1
        if status:
            changes.append({'id': oid, 'email_status': status, 'email_checked_at': now})
    for at in range(0, len(changes), 5000):
        db.bulk_update_mappings(O, changes[at:at + 5000])
    db.commit()
    left = db.scalar(select(func.count()).select_from(O).where(O.company_id == user.company_id, O.email != '', O.email_status == ''))
    return {'checked': len(rows), **counts, 'still_unchecked': left}


class ListCheck(BaseModel):
    model_config = ConfigDict(extra='forbid')
    emails: list[str] = Field(min_length=1, max_length=50_000)


@router.post('/contact-blocks/check-list')
def check_list(data: ListCheck, user: User = Depends(view), db: Session = Depends(get_db)):
    """The check to run on any mailing list before it is sent: each address is marked ok, or why it must be left out
    (on the do-not-contact list, not an email address, the domain takes no mail, or a repeat)."""
    keys = [email_key(e) for e in data.emails]
    blocked = blocked_in(db, user.company_id, 'email', {k for k in keys if k})
    domains = check_domains({k.rsplit('@', 1)[1] for k in keys if k and k not in blocked})
    seen, out = set(), []
    for raw, k in zip(data.emails, keys):
        if not k:
            status = 'invalid'
        elif k in seen:
            status = 'duplicate'
        elif k in blocked:
            status = blocked[k]
        else:
            v = email_verdict(k, domains)
            status = 'ok' if v == 'valid' else 'no_mail_server' if v == 'no_mail_server' else 'unchecked'
        if k:
            seen.add(k)
        out.append({'email': (k or raw.strip())[:200], 'status': status})
    summary: dict[str, int] = {}
    for r in out:
        summary[r['status']] = summary.get(r['status'], 0) + 1
    return {'total': len(out), 'summary': summary, 'items': out}


# ---------------------------------------------------------------- unsubscribe link (public)
class Unsubscribe(BaseModel):
    model_config = ConfigDict(extra='forbid')
    c: uuid.UUID
    e: str = Field(min_length=3, max_length=200)
    t: str = Field(min_length=32, max_length=32)


@public.post('/unsubscribe')
def unsubscribe(data: Unsubscribe, db: Session = Depends(get_db)):
    """The link at the foot of every mailer: adds the address to the sender's do-not-contact list."""
    key = email_key(data.e)
    if not key or not hmac.compare_digest(data.t, unsubscribe_token(data.c, key)):
        fail(404, 'link_invalid', 'This unsubscribe link is not valid. Reply to the email and ask to be removed instead.')
    add_blocks(db, None, data.c, [key], 'unsubscribed', 'Unsubscribe link', 'unsubscribe link')
    return {'unsubscribed': True, 'email': key}
