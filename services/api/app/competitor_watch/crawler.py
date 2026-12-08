"""Polite, rule-following page collection for competitor watch.

- robots.txt is read first and obeyed for every URL (including Crawl-delay); if it cannot be read, nothing is fetched.
- Only the configured site's own host is visited; at most `max_pages` pages per run, one at a time, with a delay between requests.
- Only HTML pages up to 2 MB are read. Product facts come from schema.org data on the page when present, so the AI step is often skipped.
"""
import json
import re
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser
import httpx

MAX_BYTES = 2 * 1024 * 1024
USER_AGENT = 'NexaHORECA-CompetitorWatch/1.0 (price and product facts; obeys robots.txt)'


class _Page(HTMLParser):
    """Collects visible text, links and JSON-LD blocks without any third-party HTML library."""
    SKIP = {'script', 'style', 'noscript', 'svg', 'template', 'iframe'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.links, self.jsonld, self._skip, self._ld, self.title = [], [], [], 0, None, ''
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'a' and a.get('href'): self.links.append(a['href'])
        if tag == 'script' and (a.get('type') or '').lower() == 'application/ld+json': self._ld = []
        if tag == 'title': self._in_title = True
        if tag in self.SKIP: self._skip += 1
        if tag in ('p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'br', 'td', 'th', 'dt', 'dd'): self.text.append('\n')

    def handle_endtag(self, tag):
        if tag == 'script' and self._ld is not None: self.jsonld.append(''.join(self._ld)); self._ld = None
        if tag == 'title': self._in_title = False
        if tag in self.SKIP and self._skip: self._skip -= 1

    def handle_data(self, data):
        if self._ld is not None: self._ld.append(data); return
        if self._in_title: self.title += data
        if not self._skip: self.text.append(data)


@dataclass
class Page:
    url: str
    title: str = ''
    text: str = ''
    links: list = field(default_factory=list)
    products: list = field(default_factory=list)   # schema.org Product objects found on the page


def parse(url, html):
    p = _Page()
    try: p.feed(html)
    except Exception: pass  # malformed markup: keep what was parsed
    text = re.sub(r'[ \t\r\f\v]+', ' ', ''.join(p.text))
    text = re.sub(r'\n\s*\n+', '\n', text).strip()
    links = []
    for href in p.links:
        absolute, _ = urldefrag(urljoin(url, href.strip()))
        if absolute.startswith(('http://', 'https://')): links.append(absolute)
    products = []
    for raw in p.jsonld:
        try: data = json.loads(raw)
        except ValueError: continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                kind = node.get('@type'); kinds = kind if isinstance(kind, list) else [kind]
                if 'Product' in kinds: products.append(node)
                stack.extend(v for k, v in node.items() if k in ('@graph', 'itemListElement', 'item', 'mainEntity'))
            elif isinstance(node, list): stack.extend(node)
    return Page(url=url, title=p.title.strip(), text=text[:20000], links=list(dict.fromkeys(links)), products=products)


def structured_facts(product):
    """Facts from a schema.org Product - no description text is kept."""
    offers = product.get('offers') or {}
    if isinstance(offers, list): offers = offers[0] if offers else {}
    if isinstance(offers, dict) and offers.get('@type') == 'AggregateOffer': price = offers.get('lowPrice') or offers.get('price')
    else: price = offers.get('price') if isinstance(offers, dict) else None
    brand = product.get('brand'); brand = brand.get('name') if isinstance(brand, dict) else brand
    availability = str((offers or {}).get('availability') or '').rsplit('/', 1)[-1].lower()
    specs = []
    for prop in product.get('additionalProperty') or []:
        if isinstance(prop, dict) and prop.get('name') and prop.get('value') not in (None, ''): specs.append({'label': str(prop['name'])[:60], 'value': str(prop['value'])[:120]})
    for key, label in (('material', 'Material'), ('color', 'Colour'), ('size', 'Size'), ('weight', 'Weight')):
        value = product.get(key)
        if isinstance(value, dict): value = value.get('value') or value.get('name')
        if value: specs.append({'label': label, 'value': str(value)[:120]})
    return {'is_product': bool(product.get('name')), 'name': str(product.get('name') or '')[:300], 'brand': str(brand or '')[:120],
            'category': str(product.get('category') or '')[:160], 'pack_size': '', 'specs': specs[:20],
            'price': str(price) if price not in (None, '') else None, 'currency': str((offers or {}).get('priceCurrency') or 'INR')[:3].upper(),
            'price_unit': '', 'availability': {'instock': 'in_stock', 'outofstock': 'out_of_stock', 'preorder': 'preorder', 'backorder': 'backorder', 'limitedavailability': 'limited'}.get(availability, 'unknown')}


class PoliteClient:
    """One host, robots-checked, rate-limited."""

    def __init__(self, base_url, delay_seconds, log, transport=None, sleep=time.sleep):
        parts = urlparse(base_url)
        self.host, self.scheme = parts.netloc.lower(), parts.scheme
        self.delay, self.log, self.sleep, self._last = delay_seconds, log, sleep, 0.0
        self.http = httpx.Client(headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xhtml+xml,application/xml'},
                                 timeout=20, follow_redirects=True, max_redirects=3, transport=transport)
        self.robots = None

    def close(self): self.http.close()

    def _wait(self):
        gap = self.delay - (time.monotonic() - self._last)
        if self._last and gap > 0: self.sleep(gap)
        self._last = time.monotonic()

    def load_robots(self):
        """True when crawling may proceed. An unreadable robots.txt (network error or 5xx) means stop; 4xx means no rules."""
        url = f'{self.scheme}://{self.host}/robots.txt'
        self._wait()
        try: r = self.http.get(url)
        except httpx.HTTPError: self.log.append({'url': url, 'outcome': 'robots.txt unreachable - run stopped'}); return False
        rp = RobotFileParser(url)
        if r.status_code >= 500: self.log.append({'url': url, 'outcome': f'robots.txt HTTP {r.status_code} - run stopped'}); return False
        rp.parse([] if r.status_code >= 400 else r.text.splitlines())
        self.robots = rp
        delay = rp.crawl_delay(USER_AGENT)
        if delay: self.delay = max(self.delay, min(float(delay), 300))
        self.log.append({'url': url, 'outcome': f'robots.txt read (HTTP {r.status_code})'})
        return True

    def allowed(self, url):
        p = urlparse(url)
        return p.netloc.lower() == self.host and p.scheme in ('http', 'https') and self.robots is not None and self.robots.can_fetch(USER_AGENT, url)

    def get(self, url, accept_xml=False):
        """HTML (or sitemap XML) text, or None. Never fetches a URL robots.txt disallows."""
        if not self.allowed(url): self.log.append({'url': url, 'outcome': 'disallowed by robots.txt or other host - skipped'}); return None
        self._wait()
        try:
            with self.http.stream('GET', url) as r:
                kind = r.headers.get('content-type', '')
                if r.status_code != 200: self.log.append({'url': url, 'outcome': f'HTTP {r.status_code}'}); return None
                if urlparse(str(r.url)).netloc.lower() != self.host: self.log.append({'url': url, 'outcome': 'redirected to another host - skipped'}); return None
                if not ('html' in kind or (accept_xml and 'xml' in kind)): self.log.append({'url': url, 'outcome': f'not a web page ({kind[:40]})'}); return None
                body = b''
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES: self.log.append({'url': url, 'outcome': 'page larger than 2 MB - skipped'}); return None
                self.log.append({'url': url, 'outcome': 'fetched'})
                return body.decode(r.encoding or 'utf-8', errors='replace')
        except httpx.HTTPError as e:
            self.log.append({'url': url, 'outcome': f'network error ({type(e).__name__})'}); return None


def sitemap_urls(xml):
    return [u.strip() for u in re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', xml or '')][:5000]


def looks_like_product(url, patterns):
    path = urlparse(url).path.lower()
    if patterns: return any(p.lower() in path for p in patterns)
    return bool(re.search(r'/(product|products|p|item|shop)/[^/]+', path))


BLOCKED_TYPES = {'image', 'media', 'font', 'stylesheet', 'texttrack', 'eventsource', 'websocket', 'manifest', 'other'}


def _site_domain(host):
    """example.com for shop.example.com; keeps two-part suffixes such as co.in."""
    parts = host.split('.')
    return '.'.join(parts[-3:]) if len(parts) > 2 and parts[-2] in ('co', 'com', 'net', 'org', 'gov', 'ac') else '.'.join(parts[-2:])


class BrowserClient(PoliteClient):
    """For sites that build their pages with JavaScript. robots.txt, the page budget and the delay apply exactly as for PoliteClient.
    Pages open in a headless browser with images, fonts, media and stylesheets blocked, and every request to other websites
    (analytics, ads) blocked, so only the page itself and the site's own data calls are loaded."""

    def __init__(self, base_url, delay_seconds, log, channel='msedge', settle_ms=1500, **kwargs):
        super().__init__(base_url, delay_seconds, log, **kwargs)
        self.channel, self.settle_ms, self._pw, self._browser, self._context = channel, settle_ms, None, None, None
        self.domain = _site_domain(self.host)

    def _page(self):
        if not self._browser:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True, **({'channel': self.channel} if self.channel else {}))
            self._context = self._browser.new_context(user_agent=USER_AGENT, java_script_enabled=True, service_workers='block', locale='en-IN')
            def route(r):
                host = urlparse(r.request.url).netloc.lower().split(':')[0]
                same_site = host == self.host.split(':')[0] or host.endswith('.' + self.domain) or host == self.domain
                if r.request.resource_type in BLOCKED_TYPES or not same_site: return r.abort()
                return r.continue_()
            self._context.route('**/*', route)
        return self._context.new_page()

    def get(self, url, accept_xml=False):
        if accept_xml: return super().get(url, accept_xml=True)   # sitemaps are plain files: no browser needed
        if not self.allowed(url): self.log.append({'url': url, 'outcome': 'disallowed by robots.txt or other host - skipped'}); return None
        self._wait()
        page = None
        try:
            page = self._page()
            response = page.goto(url, wait_until='domcontentloaded', timeout=30000)
            if response is None or response.status != 200: self.log.append({'url': url, 'outcome': f'HTTP {response.status if response else "no response"}'}); return None
            if urlparse(page.url).netloc.lower() != self.host: self.log.append({'url': url, 'outcome': 'redirected to another host - skipped'}); return None
            try: page.wait_for_load_state('networkidle', timeout=15000)
            except Exception: pass   # busy pages: read what has rendered so far
            page.wait_for_timeout(self.settle_ms)
            html = page.content()
            if len(html.encode()) > MAX_BYTES: self.log.append({'url': url, 'outcome': 'page larger than 2 MB - skipped'}); return None
            self.log.append({'url': url, 'outcome': 'fetched (browser)'})
            return html
        except Exception as e:
            self.log.append({'url': url, 'outcome': f'browser error ({type(e).__name__})'}); return None
        finally:
            if page:
                try: page.close()
                except Exception: pass

    def close(self):
        super().close()
        for closer in (lambda: self._context and self._context.close(), lambda: self._browser and self._browser.close(), lambda: self._pw and self._pw.stop()):
            try: closer()
            except Exception: pass
