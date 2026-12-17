"""Password reset: a user asks for a one-time link by email, or staff create one to pass on (RECLAIM accounts, where email may not be set up).
The answer to a request never says whether the email has an account. Links last PASSWORD_RESET_MINUTES, work once, and using one
signs the account out everywhere."""
import logging
import secrets
from datetime import timedelta
from email.message import EmailMessage
from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.security import fail, hash_token, password_hasher, password_rule, validate_password
from app.db.models import AuditEvent, AuthSession, PasswordReset, User, utcnow
from app.db.session import get_db
from app.services.access import permission_codes
from app.services.mail import reserved_address, submit

router = APIRouter(prefix='/api/v1/auth/password-reset', tags=['Authentication'])
logger = logging.getLogger(__name__)
TOKEN = Path(min_length=30, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
PER_USER_HOUR, ALL_HOUR = 3, 200
NOTICE = 'If this email has an account, a link to reset the password is on its way. It works once and expires in {m} minutes.'


class Ask(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    email: EmailStr


class Complete(BaseModel):
    model_config = ConfigDict(extra='forbid')
    token: str = Field(min_length=30, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
    password: str = Field(min_length=1, max_length=128)


def portal(user):
    return 'reclaim' if 'reclaim.portal' in permission_codes(user) else 'horeca'


def issue(db, user, created_by=None):
    """A new link for this user (older unused links stop working). Returns the token, which is never stored."""
    now = utcnow()
    db.execute(update(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)).values(used_at=now))
    token = secrets.token_urlsafe(32)
    db.add(PasswordReset(user_id=user.id, token_hash=hash_token(token), created_by=created_by, created_at=now,
                         expires_at=now + timedelta(minutes=get_settings().password_reset_minutes)))
    return token


def link(token, user):
    return f"{get_settings().frontend_base_url.rstrip('/')}/reset-password/{token}" + ('?for=reclaim' if portal(user) == 'reclaim' else '')


def deliver(user, url):
    s = get_settings(); brand = 'SevaSutra' if portal(user) == 'reclaim' else 'NexaHORECA'
    if s.mail_enabled and not reserved_address(user.email):
        message = EmailMessage(); message['Subject'] = f'Reset your {brand} password'
        message['From'] = f'{brand} <{s.mail_from_email}>'; message['To'] = user.email
        message.set_content(f'Hello {user.full_name},\n\nUse this link to set a new {brand} password. It works once and expires in '
                            f'{s.password_reset_minutes} minutes:\n\n{url}\n\nIf you did not ask for this, ignore this email; your password stays the same.\n')
        try: submit(message, s)
        except Exception: logger.exception('Password reset email could not be sent')
    elif s.environment != 'production':
        # Email is not set up: in development the link goes to the API log so the feature can be tried. Never in production.
        logger.warning('Email is not configured. Password reset link for %s: %s', user.email, url)


@router.post('/request')
def ask(data: Ask, request: Request, db: Session = Depends(get_db)):
    s = get_settings(); hour_ago = utcnow() - timedelta(hours=1)
    user = db.scalar(select(User).where(func.lower(User.email) == str(data.email).lower()))
    busy = db.scalar(select(func.count()).select_from(PasswordReset).where(PasswordReset.created_at > hour_ago, PasswordReset.created_by.is_(None))) >= ALL_HOUR
    if (user and user.is_active and user.company.is_active and not user.email.endswith('@system.invalid') and not busy and
            db.scalar(select(func.count()).select_from(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.created_at > hour_ago)) < PER_USER_HOUR):
        token = issue(db, user)
        db.add(AuditEvent(company_id=user.company_id, actor_id=user.id, action='auth.password_reset_requested', request_id=request.state.request_id))
        db.commit(); deliver(user, link(token, user))
    return {'message': NOTICE.format(m=s.password_reset_minutes)}   # the same answer whether or not the account exists


def valid(db, token, lock=False):
    q = select(PasswordReset).where(PasswordReset.token_hash == hash_token(token))
    row = db.scalar(q.with_for_update() if lock else q)
    user = row and db.get(User, row.user_id)
    if not row or row.used_at or row.expires_at <= utcnow() or not user.is_active or not user.company.is_active:
        fail(404, 'reset_link_invalid', 'This link has expired or was already used. Ask for a new one.')
    return row, user


@router.get('/{token}')
def check(token: str = TOKEN, db: Session = Depends(get_db)):
    _, user = valid(db, token)
    return {'portal': portal(user), 'password_rule': password_rule(), 'password_min_length': get_settings().password_min_length}


@router.post('/complete')
def complete(data: Complete, request: Request, db: Session = Depends(get_db)):
    row, user = valid(db, data.token, lock=True)
    validate_password(data.password)
    user.password_hash = password_hasher.hash(data.password); row.used_at = utcnow()
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    db.add(AuditEvent(company_id=user.company_id, actor_id=user.id, action='auth.password_reset', request_id=request.state.request_id))
    db.commit()
    return {'portal': portal(user)}
