"""One competitor-watch run: discover product pages, collect facts, record prices, match to our catalogue, draft suggestions.

Nothing here writes to the Product Master. A suggestion becomes a product only when a person approves it in the product editor."""
import logging
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from sqlalchemy import select
from app.core.ai_errors import public_error
from app.db.models import utcnow
from app.masters import models as master
from . import ai, crawler, models as m

logger = logging.getLogger('nexahoreca.competitor_watch')
def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')[:80] or 'item'


EVERY = {'daily': timedelta(days=1), 'weekly': timedelta(days=7), 'monthly': timedelta(days=30)}
WORD = re.compile(r'[a-z0-9]+')


def next_run(site, now):
    return now + EVERY[site.schedule] if site.schedule in EVERY else None


def price_of(value):
    if value in (None, ''): return None
    try:
        number = Decimal(re.sub(r'[^0-9.]', '', str(value).replace(',', '')))
        return number if number >= 0 else None
    except (InvalidOperation, ValueError): return None


def words(text): return {w for w in WORD.findall((text or '').lower()) if len(w) > 2}


EMBED_MATCH = 0.82


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b)); na = sum(x * x for x in a) ** 0.5; nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def best_match(db, company_id, name, cache):
    """Our closest product: by meaning when embeddings are available (cosine >= 0.82), otherwise by shared words (Jaccard >= 0.5).
    It is only a suggestion; a person can confirm or change it on the price watch."""
    if 'products' not in cache:
        rows = list(db.scalars(select(master.Product).where(master.Product.company_id == company_id, master.Product.is_active)))
        cache['products'] = [(p.id, words(p.name)) for p in rows]
        try: cache['vectors'] = list(zip([p.id for p in rows], ai.embed([p.name for p in rows]) or []))
        except Exception as e: logger.warning('Embeddings unavailable, matching by words: %s', type(e).__name__); cache['vectors'] = []
    if cache.get('vectors'):
        try:
            target = ai.embed([name])[0]
            pid, score = max(((pid, _cosine(target, vec)) for pid, vec in cache['vectors']), key=lambda t: t[1])
            if score >= EMBED_MATCH: return pid
        except Exception as e: logger.warning('Embedding match failed: %s', type(e).__name__)
    target = words(name); best, score = None, 0.0
    for pid, ws in cache['products']:
        if not ws or not target: continue
        s = len(ws & target) / len(ws | target)
        if s > score: best, score = pid, s
    return best if score >= 0.5 else None


class Stopped(Exception):
    """A person pressed Stop: finish the current page and end the run."""


def stop_check(db, run_id):
    def check():
        if db.scalar(select(m.Run.stop_requested).where(m.Run.id == run_id)): raise Stopped()
    return check


def scripted(page):
    """The page as delivered is an empty shell that the browser fills with JavaScript (no product data or product links to read)."""
    return not page.products and (len(page.text) < 800 or 'Loading...' in page.text[:400]) and len(page.links) < 15


def discover(client, site, check=lambda: None, hints=None, listings=None):
    """Product page URLs from the configured seeds (sitemaps or listing pages), in order, de-duplicated, within the page budget."""
    found, queue, seen = [], list(site.seed_urls or [site.base_url]), set()
    budget = site.max_pages
    while queue and len(found) < budget and len(seen) < budget * 2:
        url = queue.pop(0)
        if url in seen: continue
        check(); seen.add(url)
        is_sitemap = url.lower().endswith('.xml')
        body = client.get(url, accept_xml=is_sitemap)
        if body is None: continue
        if is_sitemap:
            for loc in crawler.sitemap_urls(body):
                if loc.lower().endswith('.xml'): queue.append(loc)
                elif crawler.looks_like_product(loc, site.include_patterns) and loc not in found: found.append(loc)
            continue
        page = crawler.parse(url, body)
        if hints is not None and scripted(page): hints.append(url)
        if page.products and url not in found: found.append(url)
        before = len(found)   # a seed that is itself a product page
        for link in page.links:
            if crawler.looks_like_product(link, site.include_patterns) and link not in found and client.allowed(link): found.append(link)
        if listings is not None and len(found) == before and not page.products and len(page.text) > 200: listings.append((url, page))   # a listing page without product links
    return found[:budget]


def facts_for(page, run):
    """Facts from schema.org data when the page has it; otherwise ask Claude (if configured)."""
    if page.products:
        facts = crawler.structured_facts(page.products[0])
        if facts['is_product']: return facts, 'structured'
    parsed, usage = ai.extract(page.url, page.title, page.text)
    run.ai_input_tokens += usage[0]; run.ai_output_tokens += usage[1]
    if not parsed or not parsed.is_product or not parsed.name: return None, 'ai'
    data = parsed.model_dump(); data['specs'] = [s for s in data['specs'] if s['label'] and s['value']][:20]
    return data, 'ai'


def record(db, site, run, url, facts, source, cache):
    now = utcnow()
    listing = db.scalar(select(m.Listing).where(m.Listing.site_id == site.id, m.Listing.url == url))
    price = price_of(facts.get('price'))
    if not listing:
        listing = m.Listing(company_id=site.company_id, site_id=site.id, url=url[:600], name=facts['name'][:300], first_seen_at=now)
        listing.matched_product_id = best_match(db, site.company_id, facts['name'], cache)
        db.add(listing)
    elif price is not None and listing.price is not None and price != listing.price:
        listing.previous_price, listing.price_changed_at = listing.price, now; run.price_changes += 1
    listing.name = facts['name'][:300]; listing.brand = (facts.get('brand') or '')[:120]; listing.category = (facts.get('category') or '')[:160]
    listing.pack_size = (facts.get('pack_size') or '')[:120]; listing.specs = facts.get('specs') or []
    listing.currency = (facts.get('currency') or 'INR')[:3]; listing.price_unit = (facts.get('price_unit') or '')[:60]
    listing.availability = (facts.get('availability') or 'unknown')[:30]; listing.source = source; listing.last_seen_at = now
    if price is not None: listing.price = price
    db.flush()
    db.add(m.Observation(company_id=site.company_id, listing_id=listing.id, run_id=run.id, price=price, availability=listing.availability))
    return listing


def suggest(db, listing, run, categories):
    """Unmatched listings get one draft, written in our own words. Without an API key the draft holds the facts only."""
    if listing.matched_product_id or db.scalar(select(m.Suggestion.id).where(m.Suggestion.listing_id == listing.id)): return
    facts = {'name': listing.name, 'brand': listing.brand, 'category': listing.category, 'pack_size': listing.pack_size, 'specs': listing.specs}
    draft = {'name': listing.name, 'short_description': '', 'description': '', 'category': '', 'specs': listing.specs, 'pack_size': listing.pack_size,
             'image_prompt': '', 'written_by': 'facts only'}
    try:
        written, usage = ai.draft(facts, categories)
        run.ai_input_tokens += usage[0]; run.ai_output_tokens += usage[1]
        if written: draft = {**written.model_dump(), 'written_by': 'ai'}
    except ai.NotConfigured:
        pass
    suggestion = m.Suggestion(company_id=listing.company_id, listing_id=listing.id, draft=draft); db.add(suggestion); db.flush(); run.suggestions += 1
    if draft.get('image_prompt'):
        try:
            png = ai.picture(draft['image_prompt'])
            if png: suggestion.draft = {**draft, 'image_file': save_picture(suggestion, png)}; run.pictures += 1
        except Exception as e: logger.warning('Picture for %s failed: %s', listing.url, type(e).__name__)


def picture_path(suggestion_id):
    from app.core.config import get_settings
    return get_settings().upload_dir.resolve() / 'competitor-watch' / f'{suggestion_id}.png'


def save_picture(suggestion, png):
    """Generated pictures are kept with the suggestion until a person adds them to the product (or dismisses the suggestion)."""
    if len(png) > 8 * 1024 * 1024 or not png.startswith(b'\x89PNG\r\n\x1a\n'): raise ValueError('unexpected image data')
    path = picture_path(suggestion.id); path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(png)
    return path.name


def execute(db, run, transport=None, sleep=None, browser_client=None):
    """Run one site. Commits progress as it goes so a long polite run is visible while it works."""
    site = db.get(m.Site, run.site_id)
    run.status, run.started_at, log = 'running', utcnow(), []
    db.commit()
    if not site.terms_confirmed_at:
        run.status, run.message, run.finished_at = 'blocked', "Confirm that this site's terms allow automated collection before running.", utcnow()
        db.commit(); return run
    if site.mode == 'manual':
        run.status, run.message, run.finished_at = 'blocked', 'This site is set to manual entry, so it is never visited. Add its prices on the Price watch tab.', utcnow()
        db.commit(); return run
    from app.core.config import get_settings
    extra = {'sleep': sleep} if sleep else {}
    client = (browser_client or crawler.BrowserClient)(site.base_url, site.delay_seconds, log, channel=get_settings().competitor_browser_channel, transport=transport, **extra)         if site.mode == 'browser' else crawler.PoliteClient(site.base_url, site.delay_seconds, log, transport=transport, **extra)
    cache = {}
    categories = [c.name for c in db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == site.company_id, master.ProductCategory.is_active))]
    try:
        if not client.load_robots():
            run.status, run.message = 'blocked', 'robots.txt could not be read, so nothing was fetched. The run will try again on schedule.'
            return run
        ai_ready = True
        check = stop_check(db, run.id)
        hints, listing_pages = [], []
        for url in discover(client, site, check, hints, listing_pages if site.mode == 'browser' else None):
            check()
            body = client.get(url)
            if body is None: continue
            page = crawler.parse(url, body)
            try:
                if not page.products and not ai_ready: continue
                facts, source = facts_for(page, run)
            except ai.NotConfigured as e:
                ai_ready = False; run.message = public_error(e, 500); continue
            except Exception as e:  # one bad page never stops the run
                logger.warning('Competitor page %s failed: %s', url, type(e).__name__); log.append({'url': url, 'outcome': f'extraction failed ({type(e).__name__})'}); continue
            if not facts: continue
            listing = record(db, site, run, url, facts, source, cache); run.products_seen += 1
            try: suggest(db, listing, run, categories)
            except Exception as e: logger.warning('Draft for %s failed: %s', url, type(e).__name__)
            run.pages_fetched = sum(1 for e in log if e['outcome'].startswith('fetched')); run.log = list(log[-400:])
            db.commit()
        for url, page in listing_pages:   # browser mode: pages that list products without linking to them
            check()
            if not ai_ready: break
            try:
                parsed, usage = ai.extract_list(url, page.title, page.text)
                run.ai_input_tokens += usage[0]; run.ai_output_tokens += usage[1]
            except ai.NotConfigured as e:
                run.message = public_error(e, 500); break
            except Exception as e:
                log.append({'url': url, 'outcome': f'list extraction failed ({type(e).__name__})'}); continue
            for item in (parsed.products if parsed else [])[:60]:
                if not item.name.strip(): continue
                facts = {'name': item.name, 'brand': item.brand, 'category': '', 'pack_size': item.pack_size, 'specs': [], 'price': item.price,
                         'currency': parsed.currency, 'price_unit': item.price_unit, 'availability': item.availability}
                listing = record(db, site, run, f'{url}#{slug(item.name)}', facts, 'ai-list', cache); run.products_seen += 1
                try: suggest(db, listing, run, categories)
                except Exception as e: logger.warning('Draft for %s failed: %s', item.name, type(e).__name__)
            db.commit()
        run.status = 'completed'
        if not run.message and not run.products_seen:
            run.message = ('This site builds its pages with JavaScript in the browser, so the pages the agent reads contain no products, prices '
                           'or product links. Edit the site and choose "Read with a browser", or enter its prices by hand.') if hints and site.mode != 'browser' else \
                          ('The pages were read with a browser but showed no products. Prices may need a delivery location or a login, which '
                           "the agent does not do; enter this competitor's prices by hand instead.") if hints else \
                          'No product pages found. Add start pages (a category page or the sitemap) or product page address patterns.'
    except Stopped:
        db.rollback(); run = db.get(m.Run, run.id); site = db.get(m.Site, run.site_id)
        run.status, run.message = 'cancelled', f'Stopped by a user after {run.products_seen} products.'
    except Exception as e:
        db.rollback(); run = db.get(m.Run, run.id); site = db.get(m.Site, run.site_id)
        run.status, run.message = 'failed', f'Run stopped: {type(e).__name__}'[:500]
        logger.exception('Competitor watch run failed')
    finally:
        client.close()
        run.pages_fetched = sum(1 for e in log if e['outcome'].startswith('fetched'))
        run.pages_disallowed = sum(1 for e in log if 'disallowed' in e['outcome'])
        run.log, run.finished_at = list(log[-400:]), utcnow()
        site.last_run_at = run.finished_at; site.next_run_at = next_run(site, run.finished_at)
        db.commit()
    return run


def run_due():
    """Scheduler entry: run every active site whose next run is due, one at a time."""
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        due = list(db.scalars(select(m.Site).where(m.Site.is_active, m.Site.schedule != 'manual', m.Site.terms_confirmed_at.is_not(None),
                                                   m.Site.next_run_at.is_not(None), m.Site.next_run_at <= utcnow())))
        queued = list(db.scalars(select(m.Run).where(m.Run.status == 'queued').order_by(m.Run.created_at)))
        jobs = [(r.id, None) for r in queued]
        for site in due:
            if not any(db.get(m.Run, rid).site_id == site.id for rid, _ in jobs):
                run = m.Run(company_id=site.company_id, site_id=site.id, trigger='schedule'); db.add(run); db.flush(); jobs.append((run.id, None))
        db.commit()
    for run_id, _ in jobs:
        try:
            with SessionLocal() as db: execute(db, db.get(m.Run, run_id))
        except Exception:
            logger.warning('Competitor watch run %s will be retried on the next schedule.', run_id)
