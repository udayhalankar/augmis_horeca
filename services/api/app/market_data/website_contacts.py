"""Read the email addresses and phone numbers that places publish on their own websites.

For each website domain: robots.txt is checked first, then the home page is read and up to two contact / about pages linked from it.
Emails are taken from mailto: links and page text (Cloudflare-protected addresses are decoded); phones from tel: links and Indian
number patterns. Only emails on the site's own domain or on common personal mail providers are kept, so web designers' and
widget addresses are dropped. Social networks, delivery apps and listing sites are skipped: their terms do not allow it and
they are not the place's own site.

Found details only fill empty email / phone fields, never overwrite them, and places edited by hand are left alone.

Run on the dev database (from services/api):  python -m app.market_data.website_contacts [--city Mumbai] [--limit 500] [--workers 24]"""
from __future__ import annotations

import argparse
import html as htmllib
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

AGENT = 'Mozilla/5.0 (compatible; contact-page-reader/1.0)'
ROBOT_NAME = 'contact-page-reader'
MAX_BYTES = 1_500_000
PAGES = 2   # contact / about pages read after the home page

FREE_MAIL = {'gmail.com', 'yahoo.com', 'yahoo.co.in', 'yahoo.in', 'hotmail.com', 'outlook.com', 'live.com', 'rediffmail.com', 'ymail.com',
             'icloud.com', 'aol.com', 'protonmail.com', 'proton.me', 'zoho.com', 'zohomail.in', 'msn.com', 'gmx.com', 'mail.com'}
SKIP_SITES = ('facebook.com', 'instagram.com', 'twitter.com', 'x.com', 'linkedin.com', 'youtube.com', 'zomato.com', 'swiggy.com', 'google.',
              'goo.gl', 'g.page', 'linktr.ee', 'wa.me', 'whatsapp.com', 'tripadvisor.', 'justdial.com', 'magicpin.in', 'dineout.co.in',
              'eazydiner.com', 'booking.com', 'makemytrip.com', 'goibibo.com', 'agoda.com', 'expedia.', 'airbnb.', 'oyorooms.com',
              'indiamart.com', 'sulekha.com', 'yelp.', 'foursquare.com', 'bit.ly', 'tinyurl.com', 'business.site', 'dotpe.in', 'petpooja.com',
              'thrivenow.in', 'blogspot.com', 'wordpress.com', 'wixsite.com', 'indiarestros.com', 't.me', 'pinterest.')
JUNK_EMAIL = re.compile(r'(example\.|domain\.|yourdomain|youremail|your-email|email\.com$|sentry|wixpress|@\d|\.(png|jpe?g|gif|svg|webp|css|js)$|'
                        r'^(no-?reply|donotreply|privacy|abuse|postmaster|webmaster|admin@wordpress)|godaddy|squarespace|shopify|wordpress)', re.I)
EMAIL = re.compile(r'[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,10}')
MOBILE = re.compile(r'(?<![\d+])(?:\+?91[\s.-]?|0)?([6-9]\d{4})[\s.-]?(\d{5})(?!\d)')
LANDLINE = re.compile(r'(?<![\d+])(?:\+?91[\s.-]?)?\(?0?(\d{2,4})\)?[\s.-]?(\d{3,4})[\s.-]?(\d{4})(?!\d)')
HREF = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
CFEMAIL = re.compile(r'data-cfemail\s*=\s*["\']([0-9a-fA-F]+)["\']')
TAGS = re.compile(r'<(script|style|noscript)\b.*?</\1>|<[^>]+>', re.I | re.S)
CONTACT_WORDS = re.compile(r'contact|reach|enquir|inquir|get-in-touch|about|location|find-us|visit', re.I)


def domain_of(url: str) -> str:
    host = (urlsplit(url if '//' in url else f'http://{url}').hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


def skipped_site(domain: str) -> bool:
    return not domain or '.' not in domain or any(s in domain for s in SKIP_SITES)


def _cf_decode(hexed: str) -> str:
    try:
        key = int(hexed[:2], 16)
        return ''.join(chr(int(hexed[i:i + 2], 16) ^ key) for i in range(2, len(hexed), 2))
    except ValueError:
        return ''


def phone_key(raw: str) -> str:
    """A tidy Indian number: '+91 98765 43210' for mobiles, '0' + STD code and number for landlines; '' if it does not look like one."""
    digits = re.sub(r'\D', '', raw)
    if digits.startswith('91') and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith('0') and len(digits) == 11:
        digits = digits[1:]
    if len(digits) != 10 or len(set(digits)) < 4 or digits[0] == '0':
        return ''
    if digits[0] in '6789':
        return f'+91 {digits[:5]} {digits[5:]}'
    return f'0{digits}'


def keep_email(address: str, site: str) -> bool:
    address = address.lower()
    if JUNK_EMAIL.search(address):
        return False
    host = address.rsplit('@', 1)[1]
    return host in FREE_MAIL or host == site or host.endswith('.' + site) or site.endswith('.' + host)


def extract(page: str, site: str) -> tuple[list[str], list[str], list[str]]:
    """Emails, phones and candidate contact-page links (absolute or relative, as written) from one HTML page."""
    emails: list[str] = []
    phones: list[str] = []
    links: list[str] = []
    for href, label in HREF.findall(page):
        target = htmllib.unescape(href).strip()
        low = target.lower()
        if low.startswith('mailto:'):
            emails += EMAIL.findall(unquote(target[7:].split('?')[0]))
        elif low.startswith('tel:'):
            key = phone_key(unquote(target[4:]))
            if key:
                phones.append(key)
        elif CONTACT_WORDS.search(low) or CONTACT_WORDS.search(TAGS.sub(' ', label)[:80]):
            links.append(target)
    emails += [_cf_decode(h) for h in CFEMAIL.findall(page)]
    text = htmllib.unescape(TAGS.sub(' ', page))
    emails += EMAIL.findall(text)
    for m in MOBILE.finditer(text):
        key = phone_key(m.group(1) + m.group(2))
        if key:
            phones.append(key)
    if not phones:   # landlines only when no mobile is shown, as number-like text (dates, prices, IDs) is common
        for m in LANDLINE.finditer(text):
            if 2 <= len(m.group(1)) <= 4 and 6 <= len(m.group(2) + m.group(3)) <= 8 and len(m.group(1) + m.group(2) + m.group(3)) == 10:
                key = phone_key('0' + m.group(1) + m.group(2) + m.group(3))
                if key:
                    phones.append(key)
    emails = [e.lower().strip('.') for e in emails if e and keep_email(e.strip('.'), site)]
    return list(dict.fromkeys(emails)), list(dict.fromkeys(phones)), links


def _get(client: httpx.Client, url: str) -> tuple[str, str] | None:
    """(final url, text) for an HTML page, or None."""
    with client.stream('GET', url) as r:
        if r.status_code >= 400 or 'html' not in r.headers.get('content-type', 'text/html').lower():
            return None
        body = b''
        for chunk in r.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                break
        return str(r.url), body.decode(r.encoding or 'utf-8', errors='replace')


def read_site(url: str) -> dict:
    """Read one website. Returns {'status', 'emails', 'phones', 'pages'}. A deep link that fails is retried at the site's home page."""
    result = _read_site(url)
    parts = urlsplit(url if '//' in url else f'https://{url}')
    if result['status'] == 'failed' and parts.path.strip('/') and parts.hostname:
        result = _read_site(f'{parts.scheme}://{parts.netloc}/')
    return result


def _read_site(url: str) -> dict:
    site = domain_of(url)
    if skipped_site(site):
        return {'status': 'skipped', 'emails': [], 'phones': [], 'pages': []}
    start = url if '//' in url else f'https://{url}'
    pages: list[str] = []
    for verify in (True, False):   # many small sites have expired certificates; the pages are public either way
        try:
            with httpx.Client(headers={'User-Agent': AGENT, 'Accept': 'text/html,*/*;q=0.5', 'Accept-Language': 'en-IN,en;q=0.8'},
                              timeout=httpx.Timeout(10, connect=7), follow_redirects=True, verify=verify, max_redirects=5) as client:
                robots = RobotFileParser()
                base = f'{urlsplit(start).scheme}://{urlsplit(start).netloc}'
                try:
                    r = client.get(base + '/robots.txt')
                    robots.parse(r.text.splitlines() if r.status_code == 200 and len(r.content) < 500_000 else [])
                except httpx.HTTPError:
                    robots.parse([])
                if not robots.can_fetch(ROBOT_NAME, start):
                    return {'status': 'robots', 'emails': [], 'phones': [], 'pages': []}
                got = _get(client, start)
                if not got:
                    return {'status': 'failed', 'emails': [], 'phones': [], 'pages': []}
                final, page = got
                pages.append(final)
                site = domain_of(final) if not skipped_site(domain_of(final)) else site
                emails, phones, links = extract(page, site)
                seen = {final.rstrip('/')}
                follow = []
                for link in links:
                    absolute = urljoin(final, link).split('#')[0]
                    if domain_of(absolute) == site and absolute.rstrip('/') not in seen and absolute.startswith('http'):
                        seen.add(absolute.rstrip('/'))
                        follow.append(absolute)
                follow.sort(key=lambda u: 0 if re.search(r'contact|reach|enquir|inquir|touch', u, re.I) else 1)
                for link in follow[:PAGES]:
                    if not robots.can_fetch(ROBOT_NAME, link):
                        continue
                    time.sleep(0.5)
                    try:
                        more = _get(client, link)
                    except httpx.HTTPError:
                        continue
                    if more:
                        pages.append(more[0])
                        e, p, _ = extract(more[1], site)
                        emails += e
                        phones += p
                emails, phones = list(dict.fromkeys(emails)), list(dict.fromkeys(phones))
                return {'status': 'found' if emails or phones else 'nothing', 'emails': emails, 'phones': phones, 'pages': pages}
        except httpx.ConnectError as e:
            if verify and 'CERTIFICATE' in str(e).upper():
                continue
            if start.startswith('https://'):
                start = 'http://' + start[8:]
                continue
            return {'status': 'failed', 'emails': [], 'phones': [], 'pages': pages}
        except (httpx.HTTPError, UnicodeError, ValueError):
            return {'status': 'failed', 'emails': [], 'phones': [], 'pages': pages}
    return {'status': 'failed', 'emails': [], 'phones': [], 'pages': pages}


def best_emails(found: list[str], site: str) -> str:
    """Up to three emails, site-domain addresses first, as the comma-separated value the email column holds."""
    own = [e for e in found if not e.endswith(tuple('@' + d for d in FREE_MAIL))]
    picked = (own + [e for e in found if e not in own])[:3]
    return ', '.join(picked)[:200]


def apply(outlet, result: dict, now: datetime) -> bool:
    """Fill an outlet's empty email / phone from a site result. Returns True when something was filled."""
    outlet.website_status = result['status']
    outlet.website_checked_at = now
    filled = []
    if result['emails'] and not outlet.email:
        outlet.email = best_emails(result['emails'], domain_of(outlet.website))
        outlet.email_status, outlet.email_checked_at = '', None
        filled.append('email')
    if result['phones'] and not outlet.phone:
        outlet.phone = ', '.join(result['phones'][:3])[:100]
        filled.append('phone')
    if filled:
        outlet.contacts_from = ('website: ' + ' + '.join(filled))[:40]
    return bool(filled)


def run(db, company_id=None, city: str | None = None, limit: int | None = None, workers: int = 24, recheck: bool = False, log=print) -> dict:
    """Read every unread website (one visit per domain) and fill in what is found. Commits as it goes."""
    from sqlalchemy import select
    from .models import MarketOutlet as O
    q = select(O.id, O.website).where(O.website != '', O.is_active, O.manual_edit.is_(False))
    if company_id:
        q = q.where(O.company_id == company_id)
    if city:
        q = q.where(O.city.ilike(city))
    if not recheck:
        q = q.where(O.website_checked_at.is_(None))
    by_domain: dict[str, list] = defaultdict(list)
    first_url: dict[str, str] = {}
    for oid, site in db.execute(q):
        d = domain_of(site)
        by_domain[d].append(oid)
        first_url.setdefault(d, site.strip())
    domains = list(by_domain)[:limit] if limit else list(by_domain)
    log(f'{len(domains)} websites to read for {sum(len(by_domain[d]) for d in domains)} places')
    stats: dict[str, int] = defaultdict(int)
    done = 0
    started = time.time()
    pending: list[tuple[str, dict]] = []

    def flush():
        now = datetime.now(timezone.utc)
        for d, result in pending:
            for outlet in db.scalars(select(O).where(O.id.in_(by_domain[d]))):
                if apply(outlet, result, now):
                    stats['places_filled'] += 1
        db.commit()
        pending.clear()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(read_site, first_url[d]): d for d in domains}
        for f in as_completed(futures):
            d = futures[f]
            try:
                result = f.result()
            except Exception as e:   # one bad site must not stop the run
                result = {'status': 'failed', 'emails': [], 'phones': [], 'pages': [], 'error': str(e)[:200]}
            stats[result['status']] += 1
            stats['sites_with_email'] += bool(result['emails'])
            stats['sites_with_phone'] += bool(result['phones'])
            pending.append((d, result))
            done += 1
            if len(pending) >= 100:
                flush()
            if done % 500 == 0:
                log(f'{done}/{len(domains)} sites in {int(time.time() - started)} s: {dict(stats)}')
    flush()
    log(f'done: {done} sites in {int(time.time() - started)} s: {dict(stats)}')
    return dict(stats)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--city')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--workers', type=int, default=24)
    parser.add_argument('--recheck', action='store_true', help='read sites again even if read before')
    args = parser.parse_args(argv)
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        run(db, city=args.city, limit=args.limit, workers=args.workers, recheck=args.recheck, log=lambda m: print(m, flush=True))
    finally:
        db.close()


if __name__ == '__main__':
    sys.exit(main())
