import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.schemas import LoginInput, TokenPair
from app.core.config import get_settings
from app.core.security import DUMMY_HASH, access_token, fail, hash_token, new_refresh_token, password_hasher
from app.db.models import AuditEvent, AuthSession, LoginThrottle, RefreshToken, User, utcnow
from app.services.access import user_info
from app.core.audit_context import identify


APP = 'RECLAIM app'   # sessions of RECLAIM people (not staff): long-lived and not ended by idleness


def idle_expired(session) -> bool:
    if session.client_name == APP: return False
    return session.last_seen_at + timedelta(minutes=get_settings().session_idle_minutes) <= utcnow()


def start_session(db: Session, user: User, client_name: str) -> AuthSession:
    from app.services.access import permission_codes
    settings = get_settings()
    if client_name in ('RECLAIM', APP) and 'reclaim.portal' in permission_codes(user):
        client_name, days = APP, settings.reclaim_app_session_days
    else:
        client_name = APP + ' (staff)' if client_name == APP else client_name
        days = settings.refresh_token_days
    session = AuthSession(user_id=user.id, client_name=client_name, expires_at=utcnow() + timedelta(days=days))
    db.add(session); db.flush()
    return session


def record_audit(db: Session, user: User | None, action: str, request_id: str):
    if user: identify(db,user)
    db.add(AuditEvent(company_id=user.company_id if user else None,
                      actor_id=user.id if user else None, action=action, request_id=request_id))


def issue_pair(db: Session, user: User, session: AuthSession) -> TokenPair:
    raw = new_refresh_token()
    db.add(RefreshToken(session_id=session.id, token_hash=hash_token(raw)))
    settings = get_settings()
    return TokenPair(access_token=access_token(user.id, session.id, user.company_id), refresh_token=raw,
                     expires_in=settings.access_token_minutes * 60,
                     refresh_expires_in=max(0, int((session.expires_at - utcnow()).total_seconds())), user=user_info(user))


def login(db: Session, data: LoginInput, ip: str, request_id: str) -> TokenPair:
    # PostgreSQL serializes per-account failures even when the caller changes IP.
    key = hashlib.sha256(f'account:{data.email}'.encode()).hexdigest()
    db.execute(insert(LoginThrottle).values(key=key, failures=0, window_start=utcnow()).on_conflict_do_nothing())
    throttle = db.scalar(select(LoginThrottle).where(LoginThrottle.key == key).with_for_update())
    if throttle.window_start + timedelta(minutes=15) <= utcnow():
        throttle.failures, throttle.window_start = 0, utcnow()
    if throttle.failures >= 5:
        db.commit()
        fail(429, 'login_throttled', 'Too many unsuccessful attempts. Try again after 15 minutes.')
    user = db.scalar(select(User).where(User.email == data.email))
    valid = password_hasher.verify(data.password, user.password_hash if user else DUMMY_HASH)
    if not user or not valid or not user.is_active or not user.company.is_active:
        throttle.failures += 1
        record_audit(db, user, 'auth.login_failed', request_id)
        db.commit()
        fail(401, 'invalid_credentials', 'Email or password is incorrect.')
    throttle.failures = 0
    session = start_session(db, user, data.client_name)
    pair = issue_pair(db, user, session)
    record_audit(db, user, 'auth.login', request_id)
    db.commit()
    return pair


def refresh(db: Session, raw: str, request_id: str) -> TokenPair:
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)).with_for_update())
    if not token:
        fail(401, 'invalid_refresh', 'Please sign in again.')
    session = db.scalar(select(AuthSession).where(AuthSession.id == token.session_id).with_for_update())
    user = db.get(User, session.user_id)
    if token.used_at:
        session.revoked_at = utcnow()
        record_audit(db, user, 'auth.refresh_reuse', request_id)
        db.commit()
        fail(401, 'refresh_reused', 'This session was revoked. Please sign in again.')
    if session.revoked_at or session.expires_at <= utcnow() or idle_expired(session) or not user.is_active or not user.company.is_active:
        fail(401, 'invalid_refresh', 'Please sign in again.')
    # Automatic token rotation does not extend the idle activity window.
    token.used_at = utcnow()
    pair = issue_pair(db, user, session)
    record_audit(db, user, 'auth.refresh', request_id)
    db.commit()
    return pair


def logout(db: Session, raw: str, request_id: str):
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if token:
        session = db.scalar(select(AuthSession).where(AuthSession.id == token.session_id).with_for_update())
        session.revoked_at = utcnow()
        record_audit(db, db.get(User, session.user_id), 'auth.logout', request_id)
        db.commit()
