import hashlib
import secrets
import uuid
from datetime import timedelta

import jwt
from fastapi import HTTPException
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.db.models import utcnow

password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(24))


def fail(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={'code': code, 'message': message})


def validate_password(value: str):
    minimum = get_settings().password_min_length
    common = {'password','password123','password123456789','123456789012345','qwerty1234567890','letmein123456789'}
    if (len(value) < minimum or len(value) > 128 or value.casefold() in common or len(set(value)) < 5
            or not any(c.isupper() for c in value) or not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value) or value.isalnum()):
        fail(422,'password_policy',password_rule())


def password_rule():
    return (f'Use at least {get_settings().password_min_length} characters, with letters and numbers, at least one capital letter '
            'and one special character such as ! @ # or -. Avoid common passwords.')


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def access_token(user_id: uuid.UUID, session_id: uuid.UUID, company_id: uuid.UUID) -> str:
    settings = get_settings()
    now = utcnow()
    return jwt.encode({
        'sub': str(user_id), 'sid': str(session_id), 'company_id': str(company_id),
        'type': 'access', 'iss': settings.jwt_issuer, 'aud': settings.jwt_audience,
        'iat': now, 'exp': now + timedelta(minutes=settings.access_token_minutes), 'jti': str(uuid.uuid4()),
    }, settings.jwt_secret, algorithm='HS256')


def decode_access(token: str) -> dict:
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=['HS256'],
                            audience=settings.jwt_audience, issuer=settings.jwt_issuer,
                            options={'require': ['sub', 'sid', 'company_id', 'type', 'exp', 'iat', 'jti']})
        if claims['type'] != 'access':
            raise ValueError('Invalid token type')
        for key in ('sub', 'sid', 'company_id'):
            uuid.UUID(claims[key])
        return claims
    except (jwt.PyJWTError, ValueError, TypeError):
        fail(401, 'invalid_token', 'Your session has expired. Please sign in again.')
