import json
import httpx
from sqlalchemy import select
from test_sales import sales, cmd  # noqa: F401 - fixtures
from app.competitor_watch import ai, models as m, service

SITE = 'https://rival.example'


def product_page(name, price, extra=''):
    ld = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'brand': {'@type': 'Brand', 'name': 'RivalCo'},
          'description': 'Their marketing copy that must never be stored.', 'image': 'https://rival.example/photo.jpg',
          'additionalProperty': [{'@type': 'PropertyValue', 'name': 'Material', 'value': 'Kraft paper'}],
          'offers': {'@type': 'Offer', 'price': price, 'priceCurrency': 'INR', 'availability': 'https://schema.org/InStock'}}
    return f'<html><head><title>{name}</title><script type="application/ld+json">{json.dumps(ld)}</script></head><body><h1>{name}</h1>{extra}</body></html>'


class FakeSite:
    def __init__(self, robots='User-agent: *\nDisallow: /private/\nDisallow: /product/hidden\n', robots_status=200, prices=None):
        self.requested, self.robots, self.robots_status = [], robots, robots_status
        self.prices = prices or {'cup-a': '2.50', 'cup-b': '3.10'}

    def __call__(self, request):
        path = request.url.path; self.requested.append(path)
        html = {'content-type': 'text/html; charset=utf-8'}
        if path == '/robots.txt': return httpx.Response(self.robots_status, text=self.robots, headers={'content-type': 'text/plain'})
        if path == '/sitemap.xml':
            return httpx.Response(200, text='<urlset>' + ''.join(f'<url><loc>{SITE}{p}</loc></url>' for p in ('/product/cup-a', '/product/cup-b', '/private/secret', '/product/hidden', '/product/plain')) + '</urlset>',
                                  headers={'content-type': 'application/xml'})
        if path == '/product/cup-a': return httpx.Response(200, text=product_page('Ripple Paper Cup 250 ml', self.prices['cup-a']), headers=html)
        if path == '/product/cup-b': return httpx.Response(200, text=product_page('Bamboo Stirrer Pack', self.prices['cup-b']), headers=html)
        if path == '/product/plain': return httpx.Response(200, text='<html><body><h1>Kraft Soup Bowl</h1><p>Price Rs 9 per piece</p></body></html>', headers=html)
        return httpx.Response(404, text='missing')


def make_site(db, sales, **changes):
    from app.db.models import utcnow
    values = {'name': 'Rival', 'base_url': SITE, 'seed_urls': [f'{SITE}/sitemap.xml'], 'include_patterns': ['/product/'], 'max_pages': 10,
              'delay_seconds': 7, 'schedule': 'weekly', 'terms_confirmed_at': utcnow(), **changes}
    site = m.Site(company_id=sales['company'], **values)
    db.add(site); db.commit(); return site


def run(db, site, fake, sleeps):
    r = m.Run(company_id=site.company_id, site_id=site.id); db.add(r); db.commit()
    return service.execute(db, r, transport=httpx.MockTransport(fake), sleep=sleeps.append)


def test_polite_run_obeys_robots_collects_facts_only_and_tracks_price_changes(db, sales):
    sales['product'].name = 'Ripple Paper Cup 250 ml'; db.commit()   # an existing product of ours
    site = make_site(db, sales); fake = FakeSite(); sleeps = []
    first = run(db, site, fake, sleeps)
    assert first.status == 'completed', first.message
    assert '/private/secret' not in fake.requested and '/product/hidden' not in fake.requested and fake.requested[0] == '/robots.txt'
    assert sleeps and all(s <= 7 for s in sleeps)   # waits between requests, never longer than the configured gap
    listings = {l.name: l for l in db.scalars(select(m.Listing).where(m.Listing.site_id == site.id))}
    assert set(listings) == {'Ripple Paper Cup 250 ml', 'Bamboo Stirrer Pack'}   # the page without product data is skipped when AI is not configured
    cup = listings['Ripple Paper Cup 250 ml']
    assert str(cup.price) == '2.5000' and cup.brand == 'RivalCo' and cup.specs == [{'label': 'Material', 'value': 'Kraft paper'}]
    assert cup.matched_product_id == sales['product'].id
    stored = json.dumps([l.specs for l in listings.values()]) + ''.join(l.name for l in listings.values())
    assert 'marketing copy' not in stored and 'photo.jpg' not in stored
    drafts = list(db.scalars(select(m.Suggestion).where(m.Suggestion.company_id == sales['company'])))
    assert len(drafts) == 1 and drafts[0].draft['written_by'] == 'facts only'   # only the unmatched product is suggested
    assert any(e['outcome'].startswith('disallowed') for e in first.log)
    fake.prices['cup-a'] = '2.20'
    second = run(db, site, fake, [])
    db.refresh(cup)
    assert second.price_changes == 1 and str(cup.previous_price) == '2.5000' and str(cup.price) == '2.2000'
    assert db.scalar(select(m.Suggestion).where(m.Suggestion.company_id == sales['company']).limit(1)) and len(list(db.scalars(select(m.Suggestion).where(m.Suggestion.company_id == sales['company'])))) == 1


def test_unreadable_robots_or_unconfirmed_terms_fetch_nothing(db, sales):
    site = make_site(db, sales); fake = FakeSite(robots_status=503)
    r = run(db, site, fake, [])
    assert r.status == 'blocked' and fake.requested == ['/robots.txt']
    site.terms_confirmed_at = None; db.commit(); fake = FakeSite()
    r = run(db, site, fake, [])
    assert r.status == 'blocked' and fake.requested == []


def test_ai_extracts_pages_without_product_data_and_writes_our_own_draft(db, sales, monkeypatch):
    calls = []
    def fake_parse(system, prompt, schema, max_tokens):
        calls.append(schema.__name__)
        assert '<page_text>' in prompt or '<facts>' in prompt
        if schema is ai.PageFacts: return ai.PageFacts(is_product=True, name='Kraft Soup Bowl', brand='', category='', pack_size='Pack of 50', specs=[], price='9', currency='INR', price_unit='per piece', availability='in_stock'), (1200, 80)
        return ai.Draft(name='Kraft Paper Soup Bowl', short_description='Leak-resistant bowl for hot soups.', description='Our words.', category='', specs=[], pack_size='Pack of 50', image_prompt='Brown kraft bowl on white'), (300, 200)
    monkeypatch.setattr(ai, '_parse', fake_parse)
    site = make_site(db, sales, include_patterns=['/product/plain']); fake = FakeSite()
    r = run(db, site, fake, [])
    assert r.status == 'completed' and r.ai_input_tokens == 1500
    listing = db.scalar(select(m.Listing).where(m.Listing.site_id == site.id))
    assert listing.source == 'ai' and str(listing.price) == '9.0000'
    s = db.scalar(select(m.Suggestion).where(m.Suggestion.listing_id == listing.id))
    assert s.draft['written_by'] == 'ai' and s.draft['name'] == 'Kraft Paper Soup Bowl' and s.draft['image_prompt']


def test_api_requires_terms_and_product_for_approval(client, sales, db):
    h = sales['owner']
    bad = client.post('/api/v1/competitor-watch/sites', headers=h, json={'name': 'X', 'base_url': 'ftp://nope'})
    assert bad.status_code == 422
    site = client.post('/api/v1/competitor-watch/sites', headers=h, json={'name': 'Rival', 'base_url': 'https://Rival.example/shop', 'seed_urls': ['https://other.example/a']})
    assert site.status_code == 422   # seeds must be on the same site
    site = client.post('/api/v1/competitor-watch/sites', headers=h, json={'name': 'Rival', 'base_url': 'https://Rival.example/shop'}).json()
    assert site['base_url'] == 'https://rival.example' and site['next_run_at'] is None
    assert client.post(f"/api/v1/competitor-watch/sites/{site['id']}/run", headers=h).status_code == 409
    payload = {'name': 'Rival', 'base_url': 'https://rival.example', 'terms_confirmed': True}
    site = client.put(f"/api/v1/competitor-watch/sites/{site['id']}", headers=h, json=payload).json()
    assert site['terms_confirmed'] and site['next_run_at']
    assert client.post(f"/api/v1/competitor-watch/sites/{site['id']}/run", headers=h).json()['status'] == 'queued'
    assert client.post(f"/api/v1/competitor-watch/sites/{site['id']}/run", headers=h).status_code == 409
    assert client.get('/api/v1/competitor-watch/status', headers=h).json()['ai_configured'] is False


from types import SimpleNamespace as NS  # noqa: E402
import base64  # noqa: E402
from app.core.config import get_settings  # noqa: E402

PNG = bytes([0x89]) + b'PNG' + bytes([13, 10, 26, 10]) + b'0' * 32


class FakeOpenAI:
    """Stands in for the OpenAI client: no network, deterministic answers."""
    def __init__(self, vector):
        self.calls = []
        def parse(model, max_completion_tokens, response_format, messages):
            self.calls.append(('parse', model, response_format.__name__))
            if response_format is ai.PageFacts:
                obj = ai.PageFacts(is_product=True, name='Kraft Soup Bowl', brand='', category='', pack_size='Pack of 50', specs=[], price='9', currency='INR', price_unit='per piece', availability='in_stock')
            else:
                obj = ai.Draft(name='Kraft Paper Soup Bowl', short_description='Sturdy bowl for hot soups.', description='Our words.', category='', specs=[], pack_size='Pack of 50', image_prompt='Brown kraft soup bowl, three-quarter view')
            return NS(usage=NS(prompt_tokens=1000, completion_tokens=100), choices=[NS(finish_reason='stop', message=NS(refusal=None, parsed=obj))])
        def embed(model, input):
            self.calls.append(('embed', model, len(input)))
            return NS(data=[NS(index=i, embedding=vector(t)) for i, t in enumerate(input)])
        def generate(model, prompt, size, n):
            self.calls.append(('image', model, 'no logos' in prompt))
            return NS(data=[NS(b64_json=base64.b64encode(PNG).decode())])
        self.chat = NS(completions=NS(parse=parse)); self.embeddings = NS(create=embed); self.images = NS(generate=generate)


def use_openai(monkeypatch, tmp_path, vector):
    s = get_settings()
    for k, v in (('openai_api_key', 'test-key'), ('openai_model', 'test-model'), ('openai_embedding_model', 'test-embed'), ('openai_image_model', 'test-image'), ('upload_dir', tmp_path)):
        monkeypatch.setattr(s, k, v)
    fake = FakeOpenAI(vector); monkeypatch.setattr(ai, '_openai', lambda: fake); return fake


def test_openai_matches_by_meaning_so_no_suggestion(db, sales, monkeypatch, tmp_path):
    sales['product'].name = 'Disposable Broth Container'; db.commit()
    fake = use_openai(monkeypatch, tmp_path, lambda t: [1.0, 0.0] if ('bowl' in t.lower() or 'container' in t.lower()) else [0.0, 1.0])
    assert ai.provider() == 'openai'
    site = make_site(db, sales, include_patterns=['/product/plain'])
    r = run(db, site, FakeSite(), [])
    listing = db.scalar(select(m.Listing).where(m.Listing.site_id == site.id))
    assert r.status == 'completed' and listing.source == 'ai' and listing.matched_product_id == sales['product'].id
    assert not db.scalar(select(m.Suggestion).where(m.Suggestion.listing_id == listing.id))
    assert ('parse', 'test-model', 'PageFacts') in fake.calls and any(c[0] == 'embed' for c in fake.calls)


def test_openai_drafts_with_an_original_picture_served_to_staff(client, db, sales, monkeypatch, tmp_path):
    fake = use_openai(monkeypatch, tmp_path, lambda t: [1.0, 0.0] if 'soup' in t.lower() else [0.0, 1.0])
    site = make_site(db, sales, include_patterns=['/product/plain'])
    r = run(db, site, FakeSite(), [])
    s = db.scalar(select(m.Suggestion).where(m.Suggestion.company_id == sales['company']))
    assert r.pictures == 1 and s.draft['written_by'] == 'ai' and s.draft['image_file'] == f'{s.id}.png'
    assert ('image', 'test-image', True) in fake.calls   # the picture prompt forbids logos and brand names
    picture = client.get(f'/api/v1/competitor-watch/suggestions/{s.id}/picture', headers=sales['owner'])
    assert picture.status_code == 200 and picture.content == PNG and picture.headers['content-type'] == 'image/png'
    status = client.get('/api/v1/competitor-watch/status', headers=sales['owner']).json()
    assert status['provider'] == 'openai' and status['pictures'] and status['embeddings']


def test_stop_ends_a_running_crawl_before_the_next_page(db, sales):
    site = make_site(db, sales); fake = FakeSite()
    r = m.Run(company_id=site.company_id, site_id=site.id); db.add(r); db.commit()
    original = fake.__call__
    def handler(request):
        response = original(request)
        if request.url.path == '/product/cup-a': r.stop_requested = True   # the user presses Stop while this page loads
        return response
    done = service.execute(db, r, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    assert done.status == 'cancelled' and 'Stopped by a user' in done.message
    assert '/product/cup-b' not in fake.requested and '/product/plain' not in fake.requested


def test_stop_queued_run_and_remove_site_with_everything_collected(client, db, sales, monkeypatch, tmp_path):
    use_openai(monkeypatch, tmp_path, lambda t: [0.0, 1.0] if 'soup' in t.lower() else [1.0, 0.0])
    site = make_site(db, sales, include_patterns=['/product/plain'])
    run(db, site, FakeSite(), [])
    suggestion = db.scalar(select(m.Suggestion).where(m.Suggestion.company_id == sales['company']))
    picture = tmp_path / 'competitor-watch' / f'{suggestion.id}.png'
    assert picture.is_file()
    h = sales['owner']
    queued = client.post(f'/api/v1/competitor-watch/sites/{site.id}/run', headers=h).json()
    stopped = client.post(f"/api/v1/competitor-watch/runs/{queued['id']}/stop", headers=h).json()
    assert stopped['status'] == 'cancelled'
    assert client.post(f"/api/v1/competitor-watch/runs/{queued['id']}/stop", headers=h).status_code == 409
    removed = client.delete(f'/api/v1/competitor-watch/sites/{site.id}', headers=h)
    assert removed.status_code == 200 and removed.json() == {'removed': True, 'suggestions': 1}
    db.expire_all()
    assert db.get(m.Site, site.id) is None and not picture.exists()
    assert not db.scalar(select(m.Listing).where(m.Listing.site_id == site.id)) and not db.scalar(select(m.Run).where(m.Run.site_id == site.id))
    assert client.delete(f'/api/v1/competitor-watch/sites/{site.id}', headers=h).status_code == 404


def test_javascript_built_site_gets_a_clear_message_and_address_path_becomes_start_page(client, db, sales):
    shell = '<html><head><title>Brand | Shop</title></head><body><p>Loading...</p><a href="/">Home</a><a href="/cart">Cart</a></body></html>'
    def handler(request):
        if request.url.path == '/robots.txt': return httpx.Response(404, text='')
        return httpx.Response(200, text=shell, headers={'content-type': 'text/html'})
    site = make_site(db, sales, seed_urls=[f'{SITE}/some-brand'], include_patterns=[])
    r = m.Run(company_id=site.company_id, site_id=site.id); db.add(r); db.commit()
    done = service.execute(db, r, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    assert done.status == 'completed' and 'JavaScript' in done.message
    created = client.post('/api/v1/competitor-watch/sites', headers=sales['owner'], json={'name': 'Brand', 'base_url': 'https://shop.example/kagome-foods'}).json()
    assert created['base_url'] == 'https://shop.example' and created['seed_urls'] == ['https://shop.example/kagome-foods']


def test_site_address_cannot_move_to_another_domain_once_it_has_products(client, db, sales):
    site = make_site(db, sales); run(db, site, FakeSite(), [])
    moved = client.put(f'/api/v1/competitor-watch/sites/{site.id}', headers=sales['owner'], json={'name': 'Other', 'base_url': 'https://other.example'})
    assert moved.status_code == 409 and moved.json()['error']['code'] == 'competitor_site_moved'


def test_manual_prices_entry_update_import_and_remove(client, db, sales):
    h = sales['owner']; sales['product'].code = 'OUR-CUP-1'; db.commit()
    site = client.post('/api/v1/competitor-watch/sites', headers=h, json={'name': 'Horeca One', 'base_url': 'https://horeca-one.example', 'mode': 'manual'}).json()
    assert site['mode'] == 'manual' and site['schedule'] == 'manual'
    assert client.post(f"/api/v1/competitor-watch/sites/{site['id']}/run", headers=h).json()['error']['code'] == 'manual_site'
    first = client.post('/api/v1/competitor-watch/prices', headers=h, json={'site_id': site['id'], 'name': 'Kagome Ketchup 1 kg', 'price': '210', 'availability': 'in_stock'}).json()
    again = client.post('/api/v1/competitor-watch/prices', headers=h, json={'site_id': site['id'], 'name': 'kagome ketchup 1 KG', 'price': '199'}).json()
    assert first['created'] and not again['created'] and again['price_changed'] and again['id'] == first['id']
    assert len(client.get(f"/api/v1/competitor-watch/prices/{first['id']}/history", headers=h).json()) == 2
    bad = client.post('/api/v1/competitor-watch/prices/import', headers=h, json={'site_id': site['id'], 'rows': [{'name': 'Good row', 'price': '10'}, {'name': 'X', 'price': 'abc'}]})
    assert bad.status_code == 422 and 'Row 3' in bad.json()['error']['message']
    assert not db.scalar(select(m.Listing).where(m.Listing.name == 'Good row'))   # all rows or none
    ok = client.post('/api/v1/competitor-watch/prices/import', headers=h, json={'site_id': site['id'], 'rows': [
        {'Name': 'Paper Cup 250 ml', 'Price': '₹2.40', 'Pack size': 'Pack of 50', 'Our code': 'our-cup-1'}, {'name': 'Kagome Ketchup 1 kg', 'price': '205'}]}).json()
    assert ok == {'created': 1, 'updated': 1, 'price_changes': 1}
    cup = db.scalar(select(m.Listing).where(m.Listing.name == 'Paper Cup 250 ml'))
    assert str(cup.price) == '2.4000' and cup.matched_product_id == sales['product'].id and cup.source == 'manual' and cup.url.startswith('manual:')
    assert client.put(f'/api/v1/competitor-watch/prices/{cup.id}', headers=h, json={'price': '2.10', 'availability': 'out_of_stock'}).status_code == 200
    db.refresh(cup); assert str(cup.previous_price) == '2.4000' and cup.availability == 'out_of_stock'
    assert client.delete(f'/api/v1/competitor-watch/prices/{cup.id}', headers=h).json() == {'removed': True}


def test_browser_mode_reads_listing_pages_without_product_links(db, sales, monkeypatch):
    from app.competitor_watch import crawler
    rendered = ('<html><head><title>Kagome Foods</title></head><body><h1>Kagome Foods</h1>' + '<p>Some shop chrome and filters text.</p>' * 10 +
                '<div>Kagome Tomato Ketchup 1 kg Rs 210</div><div>Kagome Pasta Sauce 500 g Rs 180</div></body></html>')
    class FakeBrowser(crawler.PoliteClient):
        def __init__(self, base_url, delay_seconds, log, channel='', **kw): super().__init__(base_url, delay_seconds, log, **kw)
        def get(self, url, accept_xml=False):
            if not self.allowed(url): return None
            self.log.append({'url': url, 'outcome': 'fetched (browser)'}); return rendered
    def fake_parse(system, prompt, schema, max_tokens):
        assert schema is ai.PageList and 'Kagome Pasta Sauce' in prompt
        return ai.PageList(currency='INR', products=[ai.ListedProduct(name='Kagome Tomato Ketchup', brand='Kagome', pack_size='1 kg', price='210', price_unit='', availability='unknown'),
                                                     ai.ListedProduct(name='Kagome Pasta Sauce', brand='Kagome', pack_size='500 g', price='180', price_unit='', availability='unknown')]), (2000, 300)
    monkeypatch.setattr(ai, '_parse', fake_parse)
    site = make_site(db, sales, mode='browser', seed_urls=[f'{SITE}/kagome-foods'], include_patterns=['/product/'])
    r = m.Run(company_id=site.company_id, site_id=site.id); db.add(r); db.commit()
    monkeypatch.setattr(ai, 'draft', lambda facts, categories: (None, (0, 0)))
    done = service.execute(db, r, transport=httpx.MockTransport(FakeSite()), sleep=lambda s: None, browser_client=FakeBrowser)
    names = {l.name: l for l in db.scalars(select(m.Listing).where(m.Listing.site_id == site.id))}
    assert done.status == 'completed' and done.pages_fetched == 1 and set(names) == {'Kagome Tomato Ketchup', 'Kagome Pasta Sauce'}
    assert names['Kagome Pasta Sauce'].source == 'ai-list' and names['Kagome Pasta Sauce'].url == f'{SITE}/kagome-foods#kagome-pasta-sauce'


def test_real_headless_browser_renders_javascript_pages():
    """Uses the installed browser (Edge by default) against a local page whose content only exists after JavaScript runs."""
    import pytest, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    pytest.importorskip('playwright')
    from app.competitor_watch import crawler
    from app.core.config import get_settings
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            seen.append(self.path)
            if self.path == '/robots.txt': body, kind = b'User-agent: *\nDisallow: /private\n', 'text/plain'
            elif self.path == '/logo.png': body, kind = b'x', 'image/png'
            else: body, kind = (b'<html><body><div id="app">Loading...</div><img src="/logo.png"><script>'
                                b'document.getElementById("app").innerHTML="<h2>Ripple Cup 250 ml</h2><span>Rs 2.50</span>";</script></body></html>'), 'text/html'
            self.send_response(200); self.send_header('Content-Type', kind); self.end_headers(); self.wfile.write(body)
    server = HTTPServer(('127.0.0.1', 0), Handler); threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    log = []; client = crawler.BrowserClient(base, 5, log, channel=get_settings().competitor_browser_channel, settle_ms=200, sleep=lambda s: None)
    try:
        assert client.load_robots()
        try: html = client.get(f'{base}/brand/kagome')
        except Exception as e: pytest.skip(f'no browser available: {e}')
        if html is None and any('browser error' in e['outcome'] for e in log): pytest.skip(f'no browser available: {log[-1]}')
        assert 'Ripple Cup 250 ml' in html and 'Rs 2.50' in html
        assert '/logo.png' not in seen   # images are blocked to keep the visit light
        assert client.get(f'{base}/private/x') is None and '/private/x' not in seen
    finally:
        client.close(); server.shutdown()
