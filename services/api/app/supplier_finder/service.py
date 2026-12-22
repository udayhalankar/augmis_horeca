"""One supplier search: find candidates, verify each on its own website, score with reasons, de-duplicate, save as leads.

Reliability rules
- A lead's facts (GSTIN, FSSAI, certifications, e-mails, phones) come only from the company's own website pages, found by
  pattern and checked, each with the page it came from. The search engine and AI only suggest which companies to look at.
- The website is read politely (robots.txt, a few pages, a delay between requests) with the same client as competitor watch.
- Companies already in the supplier master, earlier leads and opted-out domains are never added twice.
"""
import logging
import re
from urllib.parse import urlparse
from sqlalchemy import func, select
from app.core.ai_errors import public_error
from app.competitor_watch import crawler
from app.db.models import utcnow
from app.masters import models as master
from . import ai, facts, models as m

logger = logging.getLogger('nexahoreca.supplier_finder')
PAGE_HINT = re.compile(r'contact|about|reach|enquir|inquir|certif|quality|compan|profile|who-we|our-story|infrastructure', re.I)
MAILTO_RE = re.compile(r'(?:mailto:|tel:)([^"\'?<>\s]+)', re.I)
WORD = re.compile(r'[a-z0-9]+')
STOP_WORDS = {'pvt', 'ltd', 'private', 'limited', 'llp', 'and', 'the', 'india', 'co', 'company', 'enterprises', 'industries', 'traders', 'corporation'}
PAGES_PER_SITE = 4


class Stopped(Exception): pass


def domain_of(url):
    host = urlparse(url if '//' in (url or '') else f'https://{url}').netloc.lower().split(':')[0]
    return host[4:] if host.startswith('www.') else host


def name_words(name): return {w for w in WORD.findall((name or '').lower()) if w not in STOP_WORDS and len(w) > 1}


def existing_supplier(db, company_id, name, domain, gstins):
    """A supplier already in our master data: same GSTIN, same e-mail domain, or a near-identical name."""
    valid = [g['gstin'] for g in gstins if g.get('valid')]
    if valid:
        hit = db.scalar(select(master.Supplier).where(master.Supplier.company_id == company_id, master.Supplier.gstin.in_(valid)))
        if hit: return hit, f'same GSTIN as supplier {hit.name}'
    if domain and domain not in facts.FREE_MAIL:
        hit = db.scalar(select(master.Supplier).where(master.Supplier.company_id == company_id, func.lower(master.Supplier.email).like(f'%@{domain}')))
        if hit: return hit, f'same e-mail domain as supplier {hit.name}'
    target = name_words(name)
    if target:
        for s in db.scalars(select(master.Supplier).where(master.Supplier.company_id == company_id)):
            words = name_words(s.name)
            if words and len(words & target) / len(words | target) >= 0.8: return s, f'same name as supplier {s.name}'
    return None, ''


def score(lead):
    """Evidence-based 0-100 with plain reasons, so a person can see why a lead ranks where it does."""
    points, reasons = 0, []
    if lead.pages_checked: points += 10; reasons.append('+10 own website read')
    valid = [g for g in lead.gstins if g.get('valid')]
    if valid:
        points += 25; reasons.append(f'+25 GSTIN {valid[0]["gstin"]} passes the official check ({valid[0]["state"]})')
        if any(g.get('state_matches') for g in valid): points += 5; reasons.append('+5 GST state matches the area searched')
    elif lead.gstins: points -= 10; reasons.append('-10 a GSTIN on the site fails the check digit')
    else: reasons.append('No GSTIN published on the pages read')
    if lead.fssai: points += 10; reasons.append(f'+10 FSSAI licence {lead.fssai[0]["number"]} published')
    if lead.certifications:
        add = min(15, 5 * len(lead.certifications)); points += add; reasons.append(f'+{add} certifications: ' + ', '.join(c['name'] for c in lead.certifications[:5]))
    business = [e for e in lead.emails if e['kind'] == 'business']
    if business: points += 15; reasons.append(f'+15 business e-mail {business[0]["email"]}')
    elif lead.emails: points += 5; reasons.append('+5 only a personal or other e-mail address published')
    else: reasons.append('No e-mail address published')
    if lead.phones: points += 5; reasons.append('+5 phone number published')
    if lead.fit:
        add = round(lead.fit * 0.15); points += add; reasons.append(f'+{add} fit with what we buy ({lead.fit}/100)')
    return max(0, min(100, points)), reasons


def read_site(client, home, log, expected_state, check):
    """Home page plus up to three contact/about/quality pages. Returns (merged facts, pages read, text for the profile)."""
    found, pages, texts = {}, [], []
    queue = [home]
    while queue and len(pages) < PAGES_PER_SITE:
        check()
        url = queue.pop(0)
        if url in pages: continue
        body = client.get(url)
        if body is None: continue
        page = crawler.parse(url, body)
        pages.append(url)
        extra = ' '.join(MAILTO_RE.findall(body))   # addresses published as mailto:/tel: links are not in the visible text
        facts.merge(found, facts.extract(page.text + '\n' + extra, url, domain_of(home), expected_state))
        texts.append(f'[{page.title}]\n{page.text[:5000]}')
        if url == home:
            more = [l for l in page.links if domain_of(l) == domain_of(home) and PAGE_HINT.search(urlparse(l).path) and l != home]
            queue.extend(list(dict.fromkeys(more))[:PAGES_PER_SITE - 1])
    return found, pages, '\n\n'.join(texts)


def opted_out(db, company_id, email='', domain=''):
    conds = []
    if email: conds.append(func.lower(m.OptOut.email) == email.lower())
    if domain: conds.append((m.OptOut.domain == domain) & (m.OptOut.email == ''))
    from sqlalchemy import or_
    return bool(conds) and bool(db.scalar(select(m.OptOut.id).where(m.OptOut.company_id == company_id, or_(*conds)).limit(1)))


def execute(db, search, transport=None, sleep=None, delay=5):
    search.status, search.started_at, log = 'running', utcnow(), []
    db.commit()
    def check():
        if db.scalar(select(m.Search.stop_requested).where(m.Search.id == search.id)): raise Stopped()
    try:
        known = list(db.scalars(select(m.Lead.domain).where(m.Lead.company_id == search.company_id, m.Lead.domain != '')))
        suppliers = [s.name for s in db.scalars(select(master.Supplier).where(master.Supplier.company_id == search.company_id).limit(150))]
        try:
            found, citations, searches, usage = ai.find_candidates(search.categories, search.area, search.keywords, search.max_leads, known[:60] + suppliers[:60])
        except ai.NotAvailable as e:
            search.status, search.message = 'failed', public_error(e, 500); return search
        search.web_searches, search.ai_input_tokens, search.ai_output_tokens = searches, usage[0], usage[1]
        search.candidates = len(found)
        log.append({'step': 'search', 'detail': f'{len(found)} candidates from {searches} web searches', 'sources': citations[:30]})
        seen = set()
        for cand in found[:search.max_leads * 2]:
            check()
            if search.leads_created >= search.max_leads: break
            website = cand.website.strip() if cand.website.strip().startswith(('http://', 'https://')) and not ai.is_directory(cand.website) else ''
            domain = domain_of(website) if website else ''
            key = domain or cand.company_name.lower().strip()
            if not cand.company_name.strip() or key in seen: continue
            seen.add(key)
            if domain and (domain in known or opted_out(db, search.company_id, domain=domain)):
                log.append({'step': 'skip', 'detail': f'{cand.company_name}: already a lead or opted out', 'url': website}); continue
            lead = m.Lead(company_id=search.company_id, search_id=search.id, company_name=cand.company_name.strip()[:200], website=website[:300], domain=domain,
                          city=(cand.city or '')[:120], summary=(cand.supplies or '')[:2000],
                          sources=[{'url': cand.found_on, 'note': 'found in web search'}] if cand.found_on else [],
                          gstins=[], fssai=[], certifications=[], emails=[], phones=[], pages_checked=[], supplies=[], reasons=[], fit=0, status='new', note='',
                          contact_persons=[], address='', pincode='', year_established='', products=[])
            if website:
                client = crawler.PoliteClient(f'{urlparse(website).scheme}://{urlparse(website).netloc}', delay, [], transport=transport, **({'sleep': sleep} if sleep else {}))
                try:
                    if client.load_robots():
                        evidence, pages, text = read_site(client, website, client.log, search.state_code or None, check)
                        lead.pages_checked = pages; search.sites_checked += 1
                        for field in ('gstins', 'fssai', 'certifications', 'emails', 'phones'): setattr(lead, field, evidence.get(field, []))
                        if text and shared_ai_ready():
                            try:
                                prof, usage = ai.profile(lead.company_name, search.categories, text)
                                search.ai_input_tokens += usage[0]; search.ai_output_tokens += usage[1]
                                if prof:
                                    lead.summary, lead.supplies, lead.business_type = prof.summary[:2000], prof.supplies[:8], prof.business_type[:40]
                                    lead.fit = max(0, min(100, prof.fit)); lead.note = prof.fit_reason[:500]
                                    if not prof.is_supplier: lead.note = ('Website does not look like a B2B supplier. ' + lead.note)[:500]
                                    src = pages[-1] if pages else website
                                    lead.contact_persons = [{'name': x.name[:120], 'designation': x.designation[:120], 'source': src} for x in prof.contact_persons[:10] if x.name.strip()]
                                    lead.address, lead.year_established = prof.address[:500], prof.year_established[:10]
                                    lead.pincode = prof.pincode if re.fullmatch(r'[1-9]\d{5}', prof.pincode or '') else ''
                                    lead.products = [{'name': x.name[:200], 'category': x.category[:120], 'specs': x.specs[:300], 'url': ''} for x in prof.products[:40] if x.name.strip()]
                            except Exception as e: log.append({'step': 'profile', 'detail': f'{lead.company_name}: summary failed ({type(e).__name__})'})
                    else: lead.note = 'Website could not be read (robots.txt unavailable); facts not verified.'
                    log.append({'step': 'site', 'detail': f'{lead.company_name}: {len(lead.pages_checked)} pages read', 'url': website, 'requests': client.log[-8:]})
                finally: client.close()
            else: lead.note = 'No own website found; nothing could be verified. Check the source listing before approving.'
            valid = [g for g in lead.gstins if g.get('valid')]
            if valid and not lead.state: lead.state = valid[0]['state']
            dup, why = existing_supplier(db, search.company_id, lead.company_name, domain, lead.gstins)
            if dup: lead.status, lead.duplicate_supplier_id, lead.note = 'duplicate', dup.id, f'Already in suppliers: {why}.'; search.duplicates += 1
            lead.score, lead.reasons = score(lead)
            db.add(lead); db.flush(); known.append(domain)
            if not dup: search.leads_created += 1
            search.log = list(log[-200:]); db.commit()
        search.status = 'completed'
        if not search.candidates: search.message = 'The web search returned no suppliers. Try a broader area or different category words.'
    except Stopped:
        db.rollback(); search = db.get(m.Search, search.id)
        search.status, search.message = 'cancelled', f'Stopped by a user after {search.leads_created} leads.'
    except Exception as e:
        db.rollback(); search = db.get(m.Search, search.id)
        search.status, search.message = 'failed', f'Search stopped: {public_error(e)}'
        logger.exception('Supplier search failed')
    finally:
        search.log, search.finished_at = list(log[-200:]), utcnow()
        db.commit()
    return search


def shared_ai_ready():
    from app.competitor_watch import ai as shared
    return bool(shared.provider())


def run_due():
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        queued = [s.id for s in db.scalars(select(m.Search).where(m.Search.status == 'queued').order_by(m.Search.created_at).limit(3))]
    for sid in queued:
        try:
            with SessionLocal() as db: execute(db, db.get(m.Search, sid))
        except Exception: logger.warning('Supplier search %s will be retried.', sid)
