"""RECLAIM while the work is going on: a web meeting (for rituals the requester joins from afar), and the provider's location
from Start service until they mark the job complete.

- After payment either side may set a meeting: a link they paste (Google Meet, Zoom, WhatsApp…) or a Jitsi room RECLAIM makes.
- The provider must start the service, sharing their location, before marking it complete. While it runs the provider's
  page keeps sending the location; the requester sees the latest one. Sharing ends at completion; staff keep the trail."""
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, Request
from pydantic import Field, model_validator
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit
from . import models as m
from . import notify
from .completion import job, payment_of, view_for
from .history import log
from .places import Place, last_location, location_out

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM during the service'])
portal = require_permission('reclaim.portal')
EVERY = timedelta(seconds=10)    # location points closer together than this are not stored


class Meeting(Input):
    kind: Literal['link', 'jitsi']
    url: str = Field(default='', max_length=500)
    at: datetime

    @model_validator(mode='after')
    def checked(self):
        if self.at.tzinfo is None: self.at = self.at.replace(tzinfo=timezone.utc)
        if self.at < utcnow() - timedelta(hours=1): raise ValueError('Choose a time that has not passed')
        if self.at > utcnow() + timedelta(days=365): raise ValueError('Choose a time within a year')
        if self.kind == 'link':
            self.url = self.url.strip(); parts = urlsplit(self.url)
            if parts.scheme != 'https' or not parts.netloc or any(ch.isspace() for ch in self.url): raise ValueError('Paste the meeting link, starting with https://')
        else: self.url = ''
        return self


class Start(Input):
    location: Place


def released(db, case):
    """The requester has deposited the agreed price with RECLAIM, so the work can go ahead."""
    return payment_of(db, case.id) is not None


def during_out(db, case, side):
    """Meeting and live location, as each side sees them."""
    sharing = case.status == 'accepted' and case.service_started_at is not None
    out = {'meeting': {'kind': case.meeting_kind, 'url': case.meeting_url, 'at': case.meeting_at} if case.meeting_url else None,
           'service_started_at': case.service_started_at, 'sharing_location': sharing}
    if side in ('requester', 'staff') and case.service_started_at:
        last = last_location(db, case.id)
        out['provider_location'] = location_out(last) if (sharing or side == 'staff') else None
    return out


@router.put('/portal/jobs/{ident}/meeting')
def set_meeting(ident: uuid.UUID, data: Meeting, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    if case.status != 'accepted' or not released(db, case): fail(409, 'meeting_locked', 'A meeting can be set once the payment is deposited, while the work is in progress.')
    url = data.url or f'https://meet.jit.si/RECLAIM-{case.code}-{secrets.token_hex(6)}'
    changed = bool(case.meeting_url)
    case.meeting_kind, case.meeting_url, case.meeting_at = data.kind, url, data.at; case.version += 1
    when = data.at.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime('%d %b %Y, %I:%M %p IST')
    log(db, case, 'meeting', f'Web meeting {"changed" if changed else "set"} by {user.full_name} for {when} ({"Jitsi room" if data.kind == "jitsi" else urlsplit(url).netloc}).', side, user)
    notify.meeting(db, case, chosen, side, when)
    audit(db, user, request.state.request_id, 'reclaim.meeting.set', 'reclaim_cases', case.id, None, {'kind': data.kind, 'at': data.at.isoformat()})
    db.commit()
    return view_for(db, user, case, side)


@router.delete('/portal/jobs/{ident}/meeting')
def cancel_meeting(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    if case.status != 'accepted' or not case.meeting_url: fail(409, 'no_meeting', 'There is no meeting to cancel.')
    case.meeting_kind, case.meeting_url, case.meeting_at = '', '', None; case.version += 1
    log(db, case, 'meeting_cancelled', f'Web meeting cancelled by {user.full_name}.', side, user)
    audit(db, user, request.state.request_id, 'reclaim.meeting.cancelled', 'reclaim_cases', case.id); db.commit()
    return view_for(db, user, case, side)


def point(db, case, account, user, p: Place):
    db.add(m.CaseLocation(company_id=case.company_id, case_id=case.id, account_id=account.id, user_id=user.id, lat=p.lat, lng=p.lng, accuracy=p.accuracy, created_at=utcnow()))


@router.post('/portal/work/{ident}/start')
def start(ident: uuid.UUID, data: Start, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    if side != 'provider' or case.status != 'accepted' or not released(db, case): fail(409, 'case_locked', 'The service can be started once the requester has deposited the payment with SevaSutra.')
    if case.service_started_at: fail(409, 'already_started', 'The service has already started.')
    case.service_started_at = utcnow(); case.version += 1
    point(db, case, account, user, data.location)
    log(db, case, 'started', f'{user.full_name} started the service. Their location is shared with the requester until the work is marked complete.', 'provider', user)
    notify.started(db, case, chosen)
    audit(db, user, request.state.request_id, 'reclaim.service.started', 'reclaim_cases', case.id); db.commit()
    return view_for(db, user, case, side)


@router.post('/portal/work/{ident}/location')
def location(ident: uuid.UUID, data: Place, user: User = Depends(portal), db: Session = Depends(get_db)):
    """The provider's page sends this every half minute or so while the service runs."""
    account, case, chosen, side = job(db, user, ident)
    if side != 'provider' or case.status != 'accepted' or not case.service_started_at: return {'sharing': False}
    last = last_location(db, case.id)
    if not last or last.created_at <= utcnow() - EVERY:
        point(db, case, account, user, data); db.commit()
    return {'sharing': True}
