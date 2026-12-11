import uuid
from datetime import timedelta

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access, fail
from app.db.models import AuthSession, User, utcnow
from app.db.session import get_db
from app.services.access import permission_codes
from app.core.config import get_settings
from app.core.audit_context import identify

bearer = HTTPBearer(auto_error=False)
# Outside RECLAIM users are refused everywhere except these addresses, so a new or loosely guarded endpoint is never open to them.
RECLAIM_PORTAL_PATHS = ('/api/v1/auth/', '/api/v1/reclaim/portal/')


def current_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if credentials is None:
        fail(401, 'authentication_required', 'Please sign in to continue.')
    claims = decode_access(credentials.credentials)
    session = db.get(AuthSession, uuid.UUID(claims['sid']))
    user = db.get(User, uuid.UUID(claims['sub']))
    if (not session or not user or session.user_id != user.id or session.revoked_at
            or session.expires_at <= utcnow() or session.last_seen_at + timedelta(minutes=get_settings().session_idle_minutes) <= utcnow() or not user.is_active or not user.company.is_active
            or str(user.company_id) != claims['company_id']):
        fail(401, 'session_revoked', 'Your session is no longer active. Please sign in again.')
    if 'reclaim.portal' in permission_codes(user) and not request.url.path.startswith(RECLAIM_PORTAL_PATHS):
        fail(403, 'reclaim_portal_only', 'This account can be used only in the RECLAIM portal.')
    identify(db,user)
    # Persist activity even for read-only requests without committing business work.
    from sqlalchemy import update
    passive=request.url.path in ('/api/v1/auth/me','/api/v1/work/unread-count')
    if not passive and session.last_seen_at < utcnow()-timedelta(minutes=1):
        # Use this request's transaction; callers that only read also commit this
        # small update here, before any endpoint business changes begin.
        db.execute(update(AuthSession).where(AuthSession.id==session.id).values(last_seen_at=utcnow()))
        db.commit()
    return user


def require_permission(code: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if code not in permission_codes(user):
            fail(403, 'permission_denied', 'You do not have permission to access this resource.')
        return user
    return dependency
