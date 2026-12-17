"""RECLAIM sign-in by mobile number, like other consumer apps: enter the number, then the 6-digit code sent to it.

- A number with an account signs in at once, and stays signed in on that phone (see auth.APP).
- A number without one gets a short-lived registration token; registration (accounts.register) uses it, so every account's
  number is proven.
- Codes are stored hashed, expire after 10 minutes, allow 5 tries, and at most 5 are sent to a number per hour.
- SMS is simulated until a provider is connected (SMS_PROVIDER): the code is written to the server log and, outside
  production, returned to the screen so testers can type it."""
import logging
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, Request
from pydantic import Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.security import fail, hash_token
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.onboarding.service import lock_company, throttle
from app.services import auth
from . import models as m
from .accounts import mobile, open_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM sign-in by mobile'])
CODE_MINUTES, TRIES, TOKEN_MINUTES = 10, 5, 30   # codes per hour and the gap between them are settings (relaxed for browser tests)


class PhoneInput(Input):
    phone: str = Field(min_length=6, max_length=24)

    @field_validator('phone')
    @classmethod
    def phone_ok(cls, value): return mobile(value)


class CodeInput(PhoneInput):
    code: str = Field(pattern=r'^\d{6}$')


def simulated() -> bool: return not get_settings().sms_provider


def send_sms(phone: str, text: str):
    if simulated():
        if get_settings().environment != 'production': logger.warning('RECLAIM SMS (simulated) to %s: %s', phone, text)
        else: logger.warning('RECLAIM SMS (simulated) to %s***: no SMS provider is configured', phone[:-4])
        return
    raise RuntimeError('SMS provider not connected yet')   # MSG91 or Twilio goes here


def code_hash(phone, code): return hash_token(f'reclaim-otp:{phone}:{code}')


def proven_phone(db, token: str, lock=True):
    """The number a registration token proves, or None."""
    q = select(m.PhoneCode).where(m.PhoneCode.token_hash == hash_token(token), m.PhoneCode.used_at.is_(None),
                                  m.PhoneCode.verified_at > utcnow() - timedelta(minutes=TOKEN_MINUTES))
    return db.scalar(q.with_for_update() if lock else q)


def member_by_phone(db, phone):
    return db.scalar(select(m.Member).where(m.Member.phone == phone, m.Member.status == 'active'))


@router.post('/public/phone/start')
def start(data: PhoneInput, request: Request, db: Session = Depends(get_db)):
    s = open_settings(db); lock_company(db, s.company_id)
    throttle(db, s.company_id, 'reclaim-phone:' + (request.client.host if request.client else 'unknown'), get_settings().reclaim_codes_per_hour * 6)   # per network address
    now = utcnow()
    recent = list(db.scalars(select(m.PhoneCode).where(m.PhoneCode.phone == data.phone, m.PhoneCode.created_at > now - timedelta(hours=1)).order_by(m.PhoneCode.created_at.desc())))
    settings = get_settings()
    if len(recent) >= settings.reclaim_codes_per_hour: fail(429, 'too_many_codes', 'Too many codes for this number. Try again in an hour.')
    if recent and recent[0].created_at > now - timedelta(seconds=settings.reclaim_code_gap_seconds):
        fail(429, 'code_wait', f'A code was just sent. Wait {settings.reclaim_code_gap_seconds} seconds before asking again.')
    code = f'{secrets.randbelow(10 ** 6):06d}'
    for old in recent: old.expires_at = min(old.expires_at, now)      # only the newest code works
    db.add(m.PhoneCode(company_id=s.company_id, phone=data.phone, code_hash=code_hash(data.phone, code), attempts=0, expires_at=now + timedelta(minutes=CODE_MINUTES),
                       ip=(request.client.host if request.client else '')[:64], created_at=now))
    db.commit()
    send_sms(data.phone, f'{code} is your SevaSutra code. It expires in {CODE_MINUTES} minutes. Never share it with anyone.')
    out = {'sent': True, 'phone': data.phone, 'expires_in': CODE_MINUTES * 60, 'simulated': simulated()}
    if simulated() and get_settings().environment != 'production': out['test_code'] = code
    return out


@router.post('/public/phone/verify')
def verify(data: CodeInput, request: Request, db: Session = Depends(get_db)):
    s = open_settings(db)
    row = db.scalar(select(m.PhoneCode).where(m.PhoneCode.phone == data.phone, m.PhoneCode.company_id == s.company_id, m.PhoneCode.verified_at.is_(None),
                                              m.PhoneCode.expires_at > utcnow()).order_by(m.PhoneCode.created_at.desc()).limit(1).with_for_update())
    if not row: fail(400, 'code_expired', 'This code has expired. Ask for a new one.')
    if row.attempts >= TRIES: fail(429, 'code_locked', 'Too many wrong tries. Ask for a new code.')
    if not secrets.compare_digest(row.code_hash, code_hash(data.phone, data.code)):
        row.attempts += 1; db.commit()
        fail(400, 'code_wrong', 'That code is not right. Check the SMS and try again.')
    row.verified_at = utcnow()
    member = member_by_phone(db, data.phone)
    user = db.get(User, member.user_id) if member and member.user_id else None
    if user and user.is_active:
        row.used_at = utcnow()
        session = auth.start_session(db, user, auth.APP)
        pair = auth.issue_pair(db, user, session)
        auth.record_audit(db, user, 'auth.login.reclaim_phone', request.state.request_id)
        db.commit()
        return {'registered': True, **pair.model_dump(mode='json')}
    token = secrets.token_urlsafe(32); row.token_hash = hash_token(token); db.commit()
    return {'registered': False, 'phone': data.phone, 'phone_token': token}


class TokenInput(Input):
    phone_token: str = Field(min_length=20, max_length=100)


@router.post('/public/phone/registration')
def registration_phone(data: TokenInput, db: Session = Depends(get_db)):
    """The registration page shows which number it is registering. (A POST, so the token stays out of addresses and logs.)"""
    row = proven_phone(db, data.phone_token, lock=False)
    if not row: fail(404, 'phone_unverified', 'Verify your mobile number again.')
    return {'phone': row.phone}
