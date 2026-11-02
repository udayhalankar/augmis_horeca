import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access, fail
from app.db.models import AuthSession, User, utcnow
from app.db.session import get_db
from app.services.access import permission_codes

bearer = HTTPBearer(auto_error=False)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if credentials is None:
        fail(401, 'authentication_required', 'Please sign in to continue.')
    claims = decode_access(credentials.credentials)
    session = db.get(AuthSession, uuid.UUID(claims['sid']))
    user = db.get(User, uuid.UUID(claims['sub']))
    if (not session or not user or session.user_id != user.id or session.revoked_at
            or session.expires_at <= utcnow() or not user.is_active or not user.company.is_active
            or str(user.company_id) != claims['company_id']):
        fail(401, 'session_revoked', 'Your session is no longer active. Please sign in again.')
    return user


def require_permission(code: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if code not in permission_codes(user):
            fail(403, 'permission_denied', 'You do not have permission to access this resource.')
        return user
    return dependency
