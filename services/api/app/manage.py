"""Local administrator CLI. Passwords are prompted, never passed as arguments."""
import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import password_hasher, validate_password
from app.db.models import AuditEvent, User
from app.db.session import SessionLocal
from app.seed import seed_roles
from app.services.access import ROLE_DEFINITIONS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create-user'])
    parser.add_argument('--email', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--role', choices=sorted(ROLE_DEFINITIONS), required=True)
    args = parser.parse_args()
    email = str(TypeAdapter(EmailStr).validate_python(args.email)).lower()
    password = getpass(f'New passphrase (at least {get_settings().password_min_length} characters): ')
    if password != getpass('Confirm password: '):
        raise SystemExit('Password is too short or confirmation does not match.')
    validate_password(password)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit('A user with this email already exists.')
        roles = seed_roles(db)
        owner = db.scalar(select(User).where(User.email == get_settings().bootstrap_admin_email.lower()))
        if not owner:
            raise SystemExit('Run python -m app.seed first.')
        user = User(company_id=owner.company_id, email=email, full_name=args.name,
                    password_hash=password_hasher.hash(password), roles=[roles[args.role]])
        db.add(user)
        db.flush()
        db.add(AuditEvent(company_id=user.company_id, actor_id=owner.id, action='admin.user_created', request_id='local-admin-cli'))
        db.commit()
    print('User created.')


if __name__ == '__main__':
    main()
