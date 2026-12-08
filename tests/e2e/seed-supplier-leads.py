"""Browser-test helper: seeds supplier leads into the TEST database for the browser-owner's company. Prints JSON ids."""
import json, os, sys, uuid
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'services', 'api'))
url = os.environ['TEST_DATABASE_URL']
assert url.endswith('_test'), 'refusing to seed a non-test database'
os.environ['DATABASE_URL'] = url
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.db.models import User
from app.masters import models as _masters  # noqa: F401 - registers the suppliers table the lead links to
from app.onboarding.models import Settings as Registration
from app.supplier_finder import models as m

stamp = sys.argv[1]
with Session(create_engine(url)) as db:
    owner = db.scalar(select(User).where(User.email == 'browser-owner@example.com'))
    reg = db.get(Registration, owner.company_id)
    if not reg: db.add(Registration(company_id=owner.company_id, slug=f'browser-suppliers-{stamp[-6:]}', is_enabled=True, title='Become a supplier'))
    else: reg.is_enabled = True
    src = f'https://abc-{stamp}.example.in/contact'
    lead = m.Lead(company_id=owner.company_id, company_name=f'ABC Packaging {stamp}', website=f'https://abc-{stamp}.example.in/', domain=f'abc-{stamp}.example.in',
                  city='Thane', state='Maharashtra', business_type='manufacturer', summary='Makes food-grade paper cups and bagasse containers for hotels and caterers.',
                  supplies=['Paper cups', 'Bagasse containers'], fit=80, score=92,
                  reasons=['+10 own website read', '+25 GSTIN 27AAPFU0939F1ZV passes the official check (Maharashtra)', '+5 GST state matches the area searched', '+10 FSSAI licence 11522998000123 published', '+10 certifications: ISO 9001, FSSC 22000', '+15 business e-mail sales@abc.example.in', '+5 phone number published', '+12 fit with what we buy (80/100)'],
                  gstins=[{'gstin': '27AAPFU0939F1ZV', 'valid': True, 'state': 'Maharashtra', 'state_code': '27', 'pan': 'AAPFU0939F', 'state_matches': True, 'problem': '', 'source': src}],
                  fssai=[{'number': '11522998000123', 'source': src}], certifications=[{'name': 'ISO 9001', 'source': src}, {'name': 'FSSC 22000', 'source': src}],
                  emails=[{'email': f'sales@abc-{stamp}.example.in', 'kind': 'business', 'source': src}, {'email': 'owner.abc@gmail.com', 'kind': 'personal', 'source': src}],
                  phones=[{'phone': '+91 98200 12345', 'source': src}], sources=[{'url': 'https://directory.example/abc', 'note': 'found in web search'}],
                  pages_checked=[f'https://abc-{stamp}.example.in/', src], status='new', note='Core match: paper cups.')
    token = 'tok' + uuid.uuid4().hex + 'x'
    invited = m.Lead(company_id=owner.company_id, company_name=f'Invited Foods {stamp}', domain=f'invited-{stamp}.example.in', website=f'https://invited-{stamp}.example.in/',
                     status='invited', invite_email=f'info@invited-{stamp}.example.in', invite_token=token, invite_channel='manual')
    db.add_all([lead, invited]); db.commit()
    print(json.dumps({'lead': str(lead.id), 'token': token}))
