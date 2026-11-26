"""Idempotently install role definitions and a local owner; never reset passwords."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import password_hasher, validate_password
from app.db.models import Company, Permission, Role, User
from app.db.session import SessionLocal
from app.services.access import PERMISSIONS, ROLE_DEFINITIONS


def seed_roles(db: Session):
    permissions = {item.code: item for item in db.scalars(select(Permission))}
    for code, description in PERMISSIONS.items():
        if code not in permissions:
            permissions[code] = Permission(code=code, description=description)
            db.add(permissions[code])
    roles = {item.code: item for item in db.scalars(select(Role).where(Role.company_id.is_(None)))}
    for code, (name, grants) in ROLE_DEFINITIONS.items():
        if code not in roles:
            roles[code] = Role(code=code, name=name)
            db.add(roles[code])
        roles[code].permissions = [permissions[grant] for grant in sorted(grants)]
    db.flush()
    return roles


def main():
    settings = get_settings()
    if len(settings.bootstrap_admin_password) < 12:
        raise SystemExit('Set BOOTSTRAP_ADMIN_PASSWORD to at least 12 characters in .env before seeding.')
    with SessionLocal() as db:
        roles = seed_roles(db)
        email = settings.bootstrap_admin_email.lower()
        owner = db.scalar(select(User).where(User.email == email))
        if not owner:
            validate_password(settings.bootstrap_admin_password)
            company = Company(name=settings.bootstrap_company_name)
            db.add(company)
            db.flush()
            db.add(User(company_id=company.id, email=email, full_name='NexaHORECA Owner',
                        password_hash=password_hasher.hash(settings.bootstrap_admin_password), roles=[roles['owner']]))
        from app.masters.service import seed_company
        for company in db.scalars(select(Company)):
            seed_company(db, company.id)
        db.commit()
    print('Role definitions and owner account are ready. Existing account passwords were preserved.')


if __name__ == '__main__':
    main()
