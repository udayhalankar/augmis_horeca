"""Install deterministic browser-test accounts ONLY in the dedicated test database."""
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import password_hasher
from app.db.models import Company, User
from app.db.session import SessionLocal
from app.seed import seed_roles

if not get_settings().database_url.rsplit('/', 1)[-1].endswith('_test'):
    raise SystemExit('Browser test accounts may only be created in a test database.')

with SessionLocal() as db:
    roles = seed_roles(db)
    company = db.scalar(select(Company).where(Company.name == 'Browser Test Company'))
    if not company:
        company = Company(name='Browser Test Company')
        db.add(company)
        db.flush()
    for email, name, role in [('browser-owner@example.com', 'Browser Owner', 'owner'), ('browser-sales@example.com', 'Browser Executive', 'sales_executive')]:
        account = db.scalar(select(User).where(User.email == email))
        if not account:
            account = User(company_id=company.id, email=email, full_name=name, password_hash=password_hasher.hash('Browser-test-only!2026'), roles=[roles[role]])
            db.add(account)
    from app.masters.service import seed_company
    seed_company(db, company.id)
    # Isolated browser runs must not inherit public-abuse quotas from earlier runs.
    # The module's _test database guard above also protects this cleanup.
    from sqlalchemy import delete
    from app.onboarding.models import RateBucket
    db.execute(delete(RateBucket).where(RateBucket.company_id == company.id))
    finance_company=db.scalar(select(Company).where(Company.name=='Finance Browser Test Company'))
    if not finance_company:
        finance_company=Company(name='Finance Browser Test Company');db.add(finance_company);db.flush()
    seed_company(db,finance_company.id)
    for email,name in [('finance-browser-owner@example.com','Finance Browser Owner'),('finance-browser-checker@example.com','Finance Browser Checker')]:
        if not db.scalar(select(User.id).where(User.email==email)):
            db.add(User(company_id=finance_company.id,email=email,full_name=name,password_hash=password_hasher.hash('Browser-test-only!2026'),roles=[roles['owner']]))
    import os
    code=os.environ.get('MIGRATION_E2E_CODE')
    if code:
        migration_company=Company(name='Migration Browser Test '+code);db.add(migration_company);db.flush();seed_company(db,migration_company.id)
        for kind in ('owner','checker'):
            db.add(User(company_id=migration_company.id,email=f'migration-{kind}-{code}@example.com',full_name='Migration '+kind.title(),password_hash=password_hasher.hash('Browser-test-only!2026'),roles=[roles['owner']]))
    db.commit()
print('Browser test accounts are ready in the test database.')
