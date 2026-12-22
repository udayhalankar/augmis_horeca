import httpx
from sqlalchemy import select
from test_sales import sales  # noqa: F401 - fixture
from app.masters import models as master
from app.supplier_finder import ai, facts, models as m, service

# --- deterministic facts -------------------------------------------------------------------------------------------------

def test_gstin_check_digit_state_and_format():
    ok = facts.gstin_status('27AAPFU0939F1ZV', facts.state_for_area('Andheri, Mumbai'))
    assert ok['valid'] and ok['state'] == 'Maharashtra' and ok['state_matches'] and ok['pan'] == 'AAPFU0939F'
    assert facts.gstin_status('27AAPFU0939F1ZX')['problem'].startswith('Check digit')
    assert facts.gstin_status('29AAPFU0939F1ZV', '27')['valid'] is False   # changing the state changes the check digit
    assert facts.gstin_status('27AAPFU0939F1Z')['problem'] == 'Not in GSTIN format'
    assert facts.state_for_area('Bengaluru, Karnataka') == '29' and facts.state_for_area('somewhere') is None


def test_page_facts_contacts_licences_and_certifications():
    text = ('ABC Packaging LLP | GSTIN: 27AAPFU0939F1ZV | FSSAI Lic. No: 11522998000123 | ISO 9001:2015, FSSC 22000 and HACCP certified. '
            'Write to sales@abcpack.in, info@abcpack.in or rajesh.k@gmail.com. Call +91 98200 12345 / 022-2833 4455. '
            'icon@2x.png noreply@abcpack.in Order 123456789012, since 2008-2012, PIN 400001.')
    f = facts.extract(text, 'https://abcpack.in/contact', 'abcpack.in', '27')
    assert [g['gstin'] for g in f['gstins']] == ['27AAPFU0939F1ZV'] and f['gstins'][0]['source'] == 'https://abcpack.in/contact'
    assert f['fssai'][0]['number'] == '11522998000123'
    assert [c['name'] for c in f['certifications']] == ['ISO 9001', 'FSSC 22000', 'HACCP']
    assert [(e['email'], e['kind']) for e in f['emails']] == [('sales@abcpack.in', 'business'), ('info@abcpack.in', 'business'), ('rajesh.k@gmail.com', 'personal')]
    assert [p['phone'] for p in f['phones']] == ['+91 98200 12345', '+91 22 28334455']


# --- the pipeline, with a fake web search and a fake supplier website ---------------------------------------------------

HOME = '''<html><head><title>ABC Packaging</title></head><body><h1>ABC Packaging LLP - paper cups and bagasse containers</h1>
<a href="/about-us">About</a><a href="/contact">Contact</a><a href="/private/x">Staff</a><a href="https://facebook.com/abc">fb</a>
<p>Manufacturer of food-grade paper cups for hotels and caterers since 2009.</p></body></html>'''
CONTACT = '''<html><body><h1>Contact</h1><p>GSTIN 27AAPFU0939F1ZV. FSSAI Licence No. 11522998000123. ISO 9001 and FSSC 22000 certified.</p>
<a href="mailto:sales@abcpack.in">Email us</a><a href="tel:+919820012345">Call</a></body></html>'''


class Site:
    def __init__(self): self.requested = []
    def __call__(self, request):
        self.requested.append(f'{request.url.host}{request.url.path}')
        html = {'content-type': 'text/html'}
        if request.url.path == '/robots.txt': return httpx.Response(200, text='User-agent: *\nDisallow: /private/\n')
        if request.url.host == 'abcpack.in':
            if request.url.path in ('/', ''): return httpx.Response(200, text=HOME, headers=html)
            if request.url.path == '/contact': return httpx.Response(200, text=CONTACT, headers=html)
            if request.url.path == '/about-us': return httpx.Response(200, text='<html><body>About ABC: 3 plants in Thane.</body></html>', headers=html)
        if request.url.host == 'known.example': return httpx.Response(200, text='<html><body>GSTIN 29AAPFU0939F1ZR</body></html>', headers=html)
        return httpx.Response(404, text='')


def candidates(*names):
    pool = {'abc': ai.Candidate(company_name='ABC Packaging LLP', website='https://abcpack.in/', city='Thane', supplies='paper cups', found_on='https://www.indiamart.com/abc'),
            'dir': ai.Candidate(company_name='Directory Only Traders', website='https://www.indiamart.com/dot', city='Mumbai', supplies='cups', found_on='https://www.indiamart.com/dot'),
            'known': ai.Candidate(company_name='Brand New Name', website='https://known.example', city='Mumbai', supplies='cups', found_on='https://x.example')}
    return [pool[n] for n in names]


def make_search(db, sales, **kw):
    s = m.Search(company_id=sales['company'], created_by=sales['accounts']['owner'].id, categories=['paper cups'], area='Mumbai, Maharashtra', state_code='27', max_leads=5, **kw)
    db.add(s); db.commit(); return s


def test_search_verifies_each_company_on_its_own_site_and_scores_with_reasons(db, sales, monkeypatch):
    monkeypatch.setattr(ai, 'find_candidates', lambda *a: (candidates('abc', 'dir'), ['https://www.indiamart.com/abc'], 3, (5000, 600)))
    monkeypatch.setattr(service, 'shared_ai_ready', lambda: True)
    monkeypatch.setattr(ai, 'profile', lambda name, cats, text: (ai.Profile(is_supplier=True, business_type='manufacturer', summary='Makes paper cups for hotels.',
                                                                           supplies=['paper cups', 'bagasse containers'], cities_served=['Mumbai'], fit=80, fit_reason='Core match',
                                                                           contact_persons=[ai.Person(name='Ravi Shah', designation='Director')], address='Plot 4, MIDC, Mumbai 400093',
                                                                           pincode='400093', year_established='2004', products=[ai.Product(name='Ripple cup', category='Paper cups', specs='8 oz')]), (900, 120)))
    site = Site(); s = make_search(db, sales)
    done = service.execute(db, s, transport=httpx.MockTransport(site), sleep=lambda x: None)
    assert done.status == 'completed', done.message
    assert done.leads_created == 2 and done.web_searches == 3 and done.ai_input_tokens == 5900
    abc = db.scalar(select(m.Lead).where(m.Lead.domain == 'abcpack.in'))
    assert abc.gstins[0]['valid'] and abc.gstins[0]['state_matches'] and abc.gstins[0]['source'] == 'https://abcpack.in/contact'
    assert abc.fssai[0]['number'] == '11522998000123' and {c['name'] for c in abc.certifications} == {'ISO 9001', 'FSSC 22000'}
    assert abc.emails == [{'email': 'sales@abcpack.in', 'kind': 'business', 'source': 'https://abcpack.in/contact'}]   # from a mailto: link
    assert abc.phones[0]['phone'] == '+91 98200 12345' and abc.business_type == 'manufacturer' and abc.state == 'Maharashtra'
    assert abc.score == 10 + 25 + 5 + 10 + 10 + 15 + 5 + 12 and any('GSTIN 27AAPFU0939F1ZV passes' in r for r in abc.reasons)
    assert abc.contact_persons[0]['name'] == 'Ravi Shah' and abc.pincode == '400093' and abc.products[0] == {'name': 'Ripple cup', 'category': 'Paper cups', 'specs': '8 oz', 'url': ''}
    assert 'abcpack.in/private/x' not in site.requested and not any('facebook' in r for r in site.requested)
    assert len([r for r in site.requested if r.startswith('abcpack.in') and r != 'abcpack.in/robots.txt']) <= service.PAGES_PER_SITE
    other = db.scalar(select(m.Lead).where(m.Lead.company_name == 'Directory Only Traders'))
    assert other.website == '' and other.score == 0 and 'No own website' in other.note   # a directory page is never treated as the company site


def test_known_suppliers_and_earlier_leads_are_not_added_again(db, sales, monkeypatch):
    db.add(master.Supplier(company_id=sales['company'], code='SUP-KNOWN', name='Old Name Pvt Ltd', gstin='29AAPFU0939F1ZR')); db.commit()
    monkeypatch.setattr(ai, 'find_candidates', lambda *a: (candidates('known', 'abc'), [], 1, (100, 10)))
    monkeypatch.setattr(service, 'shared_ai_ready', lambda: False)
    first = service.execute(db, make_search(db, sales), transport=httpx.MockTransport(Site()), sleep=lambda x: None)
    dup = db.scalar(select(m.Lead).where(m.Lead.domain == 'known.example'))
    assert dup.status == 'duplicate' and 'same GSTIN' in dup.note and first.duplicates == 1 and first.leads_created == 1
    second = service.execute(db, make_search(db, sales), transport=httpx.MockTransport(Site()), sleep=lambda x: None)
    assert second.leads_created == 0 and db.scalar(select(m.Lead).where(m.Lead.domain == 'abcpack.in')) is not None
    assert len(list(db.scalars(select(m.Lead).where(m.Lead.domain == 'abcpack.in')))) == 1


def test_search_without_openai_fails_clearly(db, sales):
    done = service.execute(db, make_search(db, sales), transport=httpx.MockTransport(Site()), sleep=lambda x: None)
    assert done.status == 'failed' and 'OPENAI_API_KEY' in done.message


# --- review, one invitation, opt-out ----------------------------------------------------------------------------------

def test_one_invitation_per_supplier_only_to_published_address_and_opt_out_is_permanent(client, db, sales, monkeypatch):
    from app.onboarding.models import Settings as Registration
    from app.core.config import get_settings
    h = sales['owner']
    lead = m.Lead(company_id=sales['company'], company_name='ABC Packaging LLP', website='https://abcpack.in/', domain='abcpack.in',
                  emails=[{'email': 'sales@abcpack.in', 'kind': 'business', 'source': 'https://abcpack.in/contact'}], supplies=['paper cups'])
    db.add(lead); db.commit()
    url = f'/api/v1/supplier-finder/leads/{lead.id}'
    assert client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'manual'}).json()['error']['code'] == 'lead_not_approved'
    assert client.post(f'{url}/review', headers=h, json={'status': 'approved'}).json()['status'] == 'approved'
    assert client.post(f'{url}/invite', headers=h, json={'email': 'owner@abcpack.in', 'channel': 'manual'}).json()['error']['code'] == 'email_not_published'
    assert client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'manual'}).json()['error']['code'] == 'registration_closed'
    db.merge(Registration(company_id=sales['company'], slug='abc-suppliers-' + str(sales['company'])[:6], is_enabled=True, title='Suppliers')); db.commit()
    monkeypatch.setattr(get_settings(), 'frontend_base_url', 'http://127.0.0.1:4000')
    assert client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'email'}).json()['error']['code'] == 'site_address_local'
    monkeypatch.setattr(get_settings(), 'frontend_base_url', 'https://app.nexa.example')
    monkeypatch.setattr(get_settings(), 'mail_enabled', False)
    assert client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'email'}).json()['error']['code'] == 'mail_not_configured'
    sent = []
    monkeypatch.setattr(get_settings(), 'mail_enabled', True); monkeypatch.setattr(get_settings(), 'mail_from_email', 'buy@nexa.test')
    monkeypatch.setattr('app.services.mail.submit', lambda msg, s: sent.append(msg))
    invited = client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'email'})
    assert invited.status_code == 200, invited.text
    body = invited.json()['invitation']['body']
    assert '/supplier-registration/abc-suppliers-' in body and '?invite=' in body and 'BIDNET' in body and '/supplier-opt-out/' in body and sent and sent[0]['List-Unsubscribe']
    again = client.post(f'{url}/invite', headers=h, json={'email': 'sales@abcpack.in', 'channel': 'manual'})
    assert again.status_code == 409 and again.json()['error']['code'] == 'already_invited'
    token = db.scalar(select(m.Lead.invite_token).where(m.Lead.id == lead.id))
    assert client.get(f'/api/v1/public/supplier-invites/{token}').json()['opted_out'] is False
    assert client.post(f'/api/v1/public/supplier-invites/{token}/opt-out').json() == {'opted_out': True}
    assert {(o.email, o.domain, o.source) for o in db.scalars(select(m.OptOut).where(m.OptOut.company_id == sales['company']))} == {('sales@abcpack.in', '', 'link'), ('', 'abcpack.in', 'link')}
    assert service.opted_out(db, sales['company'], domain='abcpack.in')
    optout_id = db.scalar(select(m.OptOut.id).where(m.OptOut.domain == 'abcpack.in'))
    assert client.delete(f'/api/v1/supplier-finder/optouts/{optout_id}', headers=h).json()['error']['code'] == 'optout_by_supplier'
    assert client.get('/api/v1/public/supplier-invites/not-a-real-token-at-all-xyz').status_code == 404


def test_coverage_counts_leads_by_city_and_group_against_territory_targets(client, db, sales):
    from app.market_data.models import MarketTerritory
    def territory(name, grade):
        return MarketTerritory(company_id=sales['company'], city='Testpur', grade=grade, code=name, name=name)
    db.add_all([territory('T1', 'A'), territory('T2', 'C')])
    db.add_all([m.Lead(company_id=sales['company'], company_name='One', domain='one.example', city='Testpur', supplies=['Disposables & packaging'], status='approved'),
                m.Lead(company_id=sales['company'], company_name='Two', domain='two.example', city='Testpur', supplies=['Disposables & packaging', 'Furniture']),
                m.Lead(company_id=sales['company'], company_name='Gone', domain='gone.example', city='Testpur', supplies=['Furniture'], status='rejected'),
                m.Lead(company_id=sales['company'], company_name='Everywhere', domain='all.example', city='India', supplies=['Furniture'])])
    db.commit()
    out = client.get('/api/v1/supplier-finder/coverage', headers=sales['owner']).json()
    row = next(r for r in out['cities'] if r['city'] == 'Testpur')
    assert (row['territories'], row['target'], row['leads'], row['approved']) == (2, 3, 2, 1)
    assert row['groups'] == {'Disposables & packaging': 2, 'Furniture': 1}
    assert next(r for r in out['cities'] if r['city'] == 'National')['leads'] == 1
    assert out['cities'][-1]['city'] == 'National'
    leads = lambda qs: {i['company_name'] for i in client.get(f'/api/v1/supplier-finder/leads?status=all&{qs}', headers=sales['owner']).json()['items']}
    assert leads('city=testpur') == {'One', 'Two', 'Gone'}
    assert leads('city=Testpur&group=Furniture') == {'Two', 'Gone'}
    assert leads('city=National') == {'Everywhere'}


def test_owner_edits_a_lead_keeping_sources_of_unchanged_facts(client, db, sales):
    lead = m.Lead(company_id=sales['company'], company_name='Holy Land', domain='holy.example', website='https://holy.example', city='Delhi',
                  emails=[{'email': 'info@holy.example', 'kind': 'business', 'source': 'https://holy.example/contact'}], phones=[],
                  contact_persons=[], products=[{'name': 'Canned Fruit', 'category': '', 'specs': '', 'url': 'https://holy.example/p'}, {'name': 'Delhi', 'category': '', 'specs': '', 'url': ''}])
    other = m.Lead(company_id=sales['company'], company_name='Other', domain='other.example')
    db.add_all([lead, other]); db.commit()
    body = {'company_name': 'Holy Land Foods', 'website': 'holy.example', 'city': 'Delhi', 'state': 'Delhi', 'address': 'Azadpur', 'pincode': '110033',
            'business_type': 'distributor', 'supplies': ['Food & beverage distribution'], 'emails': ['INFO@holy.example', 'sales@holy.example'],
            'phones': ['+91 98100 00000'], 'contact_persons': [{'name': 'Vikas Tiwari', 'designation': 'Manager'}], 'products': ['Canned Fruit', 'Frozen Food']}
    r = client.put(f'/api/v1/supplier-finder/leads/{lead.id}', headers=sales['owner'], json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out['company_name'] == 'Holy Land Foods' and out['website'] == 'https://holy.example' and out['pincode'] == '110033'
    assert [(e['email'], e['source']) for e in out['emails']] == [('info@holy.example', 'https://holy.example/contact'), ('sales@holy.example', 'entered by hand')]
    assert [p['name'] for p in out['products']] == ['Canned Fruit', 'Frozen Food'] and out['products'][0]['url'] == 'https://holy.example/p'
    assert out['contact_persons'] == [{'name': 'Vikas Tiwari', 'designation': 'Manager', 'source': 'entered by hand'}]
    clash = client.put(f'/api/v1/supplier-finder/leads/{lead.id}', headers=sales['owner'], json={**body, 'website': 'https://other.example'})
    assert clash.status_code == 409
    bad = client.put(f'/api/v1/supplier-finder/leads/{lead.id}', headers=sales['owner'], json={**body, 'emails': ['not-an-email']})
    assert bad.status_code == 422


def test_bulk_mailer_daily_cap_do_not_contact_registration_and_one_reminder(client, db, sales, monkeypatch):
    import secrets
    from datetime import timedelta
    from app.core.config import get_settings
    from app.db.models import utcnow
    from app.market_data.models import ContactBlock
    from app.onboarding.models import Application, Settings as Registration
    h, company = sales['owner'], sales['company']
    slug = 'mailer-' + str(company)[:8]
    db.merge(Registration(company_id=company, slug=slug, is_enabled=True, title='Suppliers'))
    def lead(name, emails, status='new'):
        row = m.Lead(company_id=company, company_name=name, domain=name.lower() + '.example', status=status,
                     emails=[{'email': e, 'kind': k, 'source': 'https://x.example'} for e, k in emails])
        db.add(row); return row
    a = lead('Alpha', [('hr@alpha.example', 'other'), ('alpha.owner@gmail.com', 'personal'), ('sales@alpha.example', 'business')])
    b = lead('Bravo', [('bravo@gmail.com', 'personal')])
    c = lead('Charlie', [('hr@charlie.example', 'other')])
    d = lead('Delta', [('sales@delta.example', 'business')])
    e = lead('Echo', [('sales@echo.example', 'business')])
    db.add(ContactBlock(company_id=company, channel='email', value='sales@delta.example', reason='bounced'))
    db.commit()
    s = get_settings()
    for k, v in {'mail_enabled': True, 'mail_from_email': 'buy@nexa.test', 'frontend_base_url': 'https://app.nexa.example', 'supplier_mailer_daily_cap': 2}.items():
        monkeypatch.setattr(s, k, v)
    sent = []
    monkeypatch.setattr('app.services.mail.submit', lambda msg, st: sent.append(msg))
    F = '/api/v1/supplier-finder'
    ids = [str(x.id) for x in (a, b, c, d, e)]
    assert client.post(f'{F}/leads/bulk-review', headers=sales['field'], json={'ids': ids, 'status': 'approved'}).status_code == 403
    assert client.post(f'{F}/leads/bulk-review', headers=h, json={'ids': ids, 'status': 'approved'}).json() == {'changed': 5, 'skipped': 0}
    view = client.get(f'{F}/mailer', headers=h).json()
    assert view['ready'] == 4 and view['no_address'] == 1 and view['daily_cap'] == 2 and view['site_ready']
    r = client.post(f'{F}/leads/bulk-invite', headers=h, json={'ids': [str(x.id) for x in (c, d, a, b, e)]}).json()
    to = {x['name']: x['to'] for x in r['sent']}
    assert to == {'Alpha': 'sales@alpha.example', 'Bravo': 'bravo@gmail.com'}   # business address first; personal when that is all
    why = {x['name']: x['reason'] for x in r['skipped']}
    assert 'No published address' in why['Charlie'] and 'do-not-contact' in why['Delta'] and 'Daily limit' in why['Echo']
    assert len(sent) == 2 and r['left_today'] == 0 and sent[0]['List-Unsubscribe']   # a blocked or skipped lead does not use up the day's limit
    assert client.get(f'{F}/mailer', headers=h).json()['sent_today'] == 2
    # A registration started from Alpha's link is traced back to the invitation.
    db.refresh(a)
    start = client.post(f'/api/v1/public/suppliers/{slug}/start', json={'receipt_key': secrets.token_hex(32), 'invite': a.invite_token})
    assert start.status_code == 200, start.text
    db.refresh(a)
    assert a.status == 'registered' and a.registered_at and a.application_id == db.scalar(select(Application.id).where(Application.id == a.application_id))
    # One reminder, only for e-mailed invitations without a registration after the follow-up days.
    db.refresh(b); b.invited_at = utcnow() - timedelta(days=8); a.invited_at = utcnow() - timedelta(days=8); db.commit()
    monkeypatch.setattr(s, 'supplier_mailer_daily_cap', 50)
    sent.clear()
    assert client.post(f'{F}/leads/follow-ups', headers=h).json()['sent'] == 1
    assert [x['To'] for x in sent] == ['bravo@gmail.com'] and sent[0]['Subject'].startswith('Reminder')
    assert client.post(f'{F}/leads/follow-ups', headers=h).json()['sent'] == 0   # never twice
