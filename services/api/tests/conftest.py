import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[3]
values = dotenv_values(ROOT / '.env', encoding='utf-8-sig')
test_url = os.environ.get('TEST_DATABASE_URL') or values.get('TEST_DATABASE_URL')
if not test_url or not make_url(test_url).database.endswith('_test') or test_url == values.get('DATABASE_URL'):
    raise RuntimeError('Configure a separate TEST_DATABASE_URL ending in _test. Application data is never used for tests.')
os.environ['DATABASE_URL'] = test_url
os.environ['REPEAT_SCHEDULER_ENABLED'] = 'false'
os.environ['SERVICE_SCHEDULER_ENABLED'] = 'false'
os.environ['APPROVAL_SCHEDULER_ENABLED'] = 'false'
os.environ['WORK_SCHEDULER_ENABLED'] = 'false'
os.environ['MAIL_ENABLED'] = 'false'
os.environ['SECURITY_RATE_LIMIT'] = '10000'
os.environ['BACKUP_SCHEDULER_ENABLED'] = 'false'
os.environ['COMPETITOR_WATCH_SCHEDULER_ENABLED'] = 'false'
os.environ['SUPPLIER_FINDER_SCHEDULER_ENABLED'] = 'false'
os.environ['ANTHROPIC_API_KEY'] = ''
os.environ['OPENAI_API_KEY'] = ''
os.environ['GEMINI_API_KEY'] = ''   # tests never call a real AI provider
os.environ['CASHFREE_CLIENT_ID'] = ''   # nor a real GST check
os.environ['CASHFREE_CLIENT_SECRET'] = ''
os.environ['RECLAIM_NOTIFY_SCHEDULER_ENABLED'] = 'false'   # tests send nothing
os.environ['WHATSAPP_ACCESS_TOKEN'] = ''
os.environ['AI_PROVIDER'] = 'auto'
os.environ['BUSINESS_EVENTS_SCHEDULER_ENABLED'] = 'false'
os.environ['AUCTION_SCHEDULER_ENABLED'] = 'false'
os.environ['AUTO_SOURCING_SCHEDULER_ENABLED'] = 'false'

from fastapi.testclient import TestClient
from fastapi import Request
from app.main import app
from app.db.models import Company, User
from app.db.session import get_db
from app.core.security import password_hasher
from app.seed import seed_roles


@pytest.fixture(scope='session')
def engine():
    command.upgrade(Config(str(ROOT / 'services/api/alembic.ini')), 'head')
    engine = create_engine(test_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with engine.connect() as connection:
        outer = connection.begin()
        session = Session(bind=connection, join_transaction_mode='create_savepoint', expire_on_commit=False)
        yield session
        session.close()
        outer.rollback()


@pytest.fixture
def accounts(db):
    roles = seed_roles(db)
    company = Company(name='Foundation Test Company')
    other_company = Company(name='Other Test Company')
    db.add_all([company, other_company])
    db.flush()
    hashed = password_hasher.hash('A-long-test-password!42')
    owner = User(company_id=company.id, email='owner@example.com', full_name='Test Owner', password_hash=hashed, roles=[roles['owner']])
    field = User(company_id=company.id, email='field@example.com', full_name='Test Executive', password_hash=hashed, roles=[roles['sales_executive']])
    other = User(company_id=other_company.id, email='other@example.com', full_name='Other Owner', password_hash=hashed, roles=[roles['owner']])
    db.add_all([owner, field, other])
    db.commit()
    return {'owner': owner, 'field': field, 'other': other, 'password': 'A-long-test-password!42'}


@pytest.fixture
def client(db):
    def test_session(request: Request):
        from app.core.audit_context import request_context
        request_context(db,request)
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            # Production closes a request's session. Recover this shared test
            # session after an expected constraint failure without losing prior
            # requests committed into the outer test transaction.
            if not db.is_active:
                db.rollback()
    app.dependency_overrides[get_db] = test_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()

