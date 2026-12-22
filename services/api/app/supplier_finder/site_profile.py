"""Read a supplier's own website without AI: who they are, how to reach them and what they sell.

Pages read (at most 6, robots.txt respected): the home page, contact / about / profile pages, and up to two product-listing pages.
From them: company name, business type (manufacturer, wholesaler, distributor, stockist, trader, exporter), contact people
(names next to Proprietor / Director / CEO / Partner / Manager / Contact person), postal address with pincode, emails, phones,
GSTIN, FSSAI, certifications, and product names (product links and headings). Every fact keeps the page it came from.

Used by artifacts/suppliers to turn a list of supplier websites (found by web search) into supplier leads."""
from __future__ import annotations

import html as htmllib
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from . import facts

AGENT = 'Mozilla/5.0 (compatible; supplier-page-reader/1.0)'
ROBOT = 'supplier-page-reader'
MAX_PAGES = 6
TAGS = re.compile(r'<(script|style|noscript|svg)\b.*?</\1>|<[^>]+>', re.I | re.S)
LINK = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
CONTACT = re.compile(r'contact|reach|enquir|inquir|about|profile|company|who-we-are', re.I)
PRODUCTS = re.compile(r'product|catalog|range|collection|shop|categor|our-?items', re.I)
ROLES = r'(?:Proprietor|Proprietress|Managing Director|Director|Founder|Co-Founder|CEO|Chief Executive Officer|Partner|Owner|General Manager|Sales Manager|Manager|Contact Person|Chairman)'
PERSON_AFTER = re.compile(rf'{ROLES}\s*[:\-–(]?\s*((?:Mr\.?|Ms\.?|Mrs\.?|Dr\.?|Shri)?\s*[A-Z][a-z]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z]+){{1,3}})')
PERSON_BEFORE = re.compile(rf'((?:Mr\.?|Ms\.?|Mrs\.?|Dr\.?|Shri)?\s*[A-Z][a-z]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z]+){{1,3}})\s*[,(\-–|]\s*\(?({ROLES})\)?')
PINCODE = re.compile(r'\b([1-9]\d{2})\s?(\d{3})\b')
ADDRESS_HINT = re.compile(r'(?:address|office|factory|works|godown|warehouse|registered|unit|shop|plot|gala|survey|road|marg|lane|nagar|estate|midc|sector)', re.I)
BAD_NAME_WORDS = {'Our', 'The', 'Your', 'Contact', 'About', 'Read', 'More', 'View', 'Home', 'Products', 'Call', 'Send', 'Get', 'Quote', 'Company', 'Team',
                  'Privacy', 'Policy', 'Terms', 'All', 'Rights', 'Reserved', 'Private', 'Limited', 'Pvt', 'Ltd', 'Industries', 'Enterprises', 'Mumbai', 'India',
                  'Reach', 'Us', 'Name', 'Registered', 'Address', 'Info', 'Information', 'Details', 'Message', 'Email', 'Phone', 'Mobile', 'Office', 'Sales',
                  'Year', 'Key', 'Color', 'Colour', 'Size', 'Desks', 'Chairs', 'Tables', 'Trolley', 'Baby', 'Room', 'Service', 'Nature', 'Business',
                  'Managing', 'Director', 'Proprietor', 'Partner', 'Owner', 'Founder', 'Ceo', 'CEO', 'Manager', 'Executive', 'Head', 'Establishment',
                  'Legal', 'Status', 'Firm', 'Employees', 'Turnover', 'Annual', 'Gst', 'GST', 'No', 'Number', 'Products', 'Range',
                  'Statutory', 'Profile', 'Welcome', 'Certificates', 'Blogs', 'Awards', 'Won', 'Banquet', 'Chair'}
TYPES = [('manufacturer', r'\bmanufactur'), ('exporter', r'\bexporter'), ('distributor', r'\bdistributor'), ('wholesaler', r'\bwholesal'),
         ('stockist', r'\bstockist'), ('dealer', r'\bdealer'), ('supplier', r'\bsupplier'), ('trader', r'\btrader')]
NAV_WORDS = {'home', 'about', 'about us', 'contact', 'contact us', 'products', 'our products', 'gallery', 'blog', 'enquiry', 'send enquiry', 'login',
             'cart', 'faq', 'careers', 'sitemap', 'privacy policy', 'terms', 'shop', 'view all', 'read more', 'more', 'next', 'previous', 'company profile',
             'testimonials', 'clients', 'services', 'infrastructure', 'quality', 'certificates', 'videos', 'news', 'events', 'download brochure', 'catalogue',
             'profile', 'site map', 'photos', 'products & services', 'our product range', 'our range', 'product range', 'useful links',
             'company factsheet', 'nature of business', 'our locations', 'become a customer', 'continue shopping', 'get in touch', 'shop now',
             'new arrivals', 'best sellers', 'featured products', 'all products', 'categories', 'our brands', 'brands', 'reviews', 'track order'}


def text_of(page: str) -> str:
    return re.sub(r'[ \t\r\f\v]+', ' ', htmllib.unescape(TAGS.sub('\n', page)))


def domain_of(url: str) -> str:
    host = (urlsplit(url if '//' in url else f'https://{url}').hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


COMPANY_WORDS = re.compile(r'\b(pvt|ltd|llp|industries|enterprises?|traders?|trading|corporation|company|co\.|sons|packaging|polymers?|plast|products|agencies|exports?|international|hospitality|equipments?|textiles?|linens?|chemicals?)\b', re.I)


def company_name(page: str, domain: str) -> str:
    text = text_of(page)
    m = re.search(r'(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]?\s*(?:\d{4})?)?\s*(?:by\s*|-\s*)?([A-Z][A-Za-z0-9&.,\' ]{2,70}?)(?=\s*[.|]|\s*all rights|\s*\d{4}|\s*$|\s*\n)', text, re.I)
    if m and COMPANY_WORDS.search(m.group(1)) and len(m.group(1).split()) <= 8:
        return m.group(1).strip(' .,')[:200]
    for pattern in (r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)', r'<title[^>]*>(.*?)</title>'):
        m = re.search(pattern, page, re.I | re.S)
        if m:
            name = htmllib.unescape(re.sub(r'\s+', ' ', m.group(1))).strip()
            parts = [p.strip() for p in re.split(r'\s[|\-–—:]\s', name) if p.strip()]
            # Prefer the part that looks like a company name (has Pvt / Ltd / Industries / Enterprises / & Co ...)
            for part in parts:
                if COMPANY_WORDS.search(part) and not re.search(r'\b(manufacturer|supplier|in mumbai|in india|wholesaler|dealer)\b', part, re.I):
                    return part[:200]
            if parts:
                return min(parts, key=len)[:200] if len(parts[0]) > 60 else parts[0][:200]
    return domain


def business_types(text: str) -> list[str]:
    head = text[:20000]
    return [t for t, p in TYPES if re.search(p, head, re.I)]


def people(text: str, source: str) -> list[dict]:
    found = []
    for m in PERSON_AFTER.finditer(text):
        role = re.match(ROLES, m.group(0)).group(0)
        found.append((m.group(1), role))
    for m in PERSON_BEFORE.finditer(text):
        found.append((m.group(1), m.group(2)))
    out, seen = [], set()
    for name, role in found:
        name = clean_person(name)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({'name': name[:120], 'designation': role[:120], 'source': source})
    return out[:6]


def address(text: str) -> tuple[str, str]:
    """The first line-group that looks like a postal address with a pincode, and that pincode."""
    lines = [l.strip(' ,') for l in text.split('\n') if l.strip()]
    for i, line in enumerate(lines):
        m = PINCODE.search(line)
        if not m or len(line) > 300:
            continue
        prev = [l for l in lines[max(0, i - 2):i] if ADDRESS_HINT.search(l) and '@' not in l and len(l) < 200]
        window = ' '.join(prev + [line]) if len(line) < 60 else line
        if not ADDRESS_HINT.search(window) and ',' not in window:
            continue
        window = re.sub(r'^.*?(?:contact info(?:rmation)?|contact us|address|reach us|find us|visit us)\s*[:\-]?\s*', '', window, flags=re.I)
        window = re.sub(r'\S+@\S+\s*', '', window)
        pin = m.group(1) + m.group(2)
        window = re.sub(r'^(?:address|office address|registered office|factory|our address)\s*[:\-]?\s*', '', window, flags=re.I)
        return re.sub(r'\s+', ' ', window)[:500], pin
    return '', ''


PRODUCT_NOISE = re.compile(r'\b(call|whatsapp|email|enquir|quote|login|sign|cart|read more|view|click|follow|copyright|rights|menu|skip|message|quick links|find us|'
                           r'details|information|looking for|why choose|testimonial|our clients|contact|about|welcome|subscribe|newsletter|address|'
                           r'location|customer|business|solutions?|we suggest|let\'s|your|factsheet|links|sitemap|account|wishlist|checkout|our|history|values|'
                           r'presence|network|mission|vision|establishment|employees|legal|turnover|sets us|team|company|services|more|overview|'
                           r'certificat|award|career|policy|terms|blog|news|gallery|video|download|brochure|faq|shipping|refund|return|visit us|socials?|locate us|'
                           r'mail us|who we are|importance|^products?$|office$|^warehouses?$|^branch(es)?$|head ?quarters?|our presence|'
                           r'partners?|what we do|what we offer|browse|\d+ products?|private limited|pvt|llp)\b|[✕×]|\b[a-z]+\. [a-z]+\. ')
# Branch and delivery lists on supplier sites are often read as products: a bare place name is never a product.
PLACE_NAMES = {x.lower() for x in (
    'Agra Ahmedabad Aligarh Amritsar Aurangabad Bareilly Bengaluru Bangalore Bhopal Bhubaneswar Chandigarh Chennai Coimbatore Dhanbad Faridabad '
    'Ghaziabad Gurgaon Gurugram Guwahati Gwalior Howrah Hyderabad Indore Jabalpur Jaipur Jalandhar Jodhpur Kanpur Kochi Kolkata Kota Lucknow Ludhiana '
    'Madurai Meerut Moradabad Mumbai Mysuru Mysore Nagpur Nashik Noida Patna Prayagraj Pune Raipur Rajkot Ranchi Saharanpur Salem Solapur Srinagar '
    'Surat Thane Tiruchirappalli Trichy Vadodara Varanasi Vijayawada Visakhapatnam Vizag Delhi Sonipat Panchkula Bhiwandi Goa Mangalore Mangaluru '
    'Udaipur Dehradun Shimla Jammu Mohali Zirakpur Panipat Karnal Ambala Noida Kerala Gujarat Maharashtra Karnataka Rajasthan Punjab Haryana Bihar '
    'Odisha Assam Telangana Uttarakhand Jharkhand Chhattisgarh Tripura Manipur Meghalaya Nagaland Mizoram Sikkim Kozhikode Thiruvananthapuram '
    'Trivandrum Vapi Bharuch Anand Nellore Tirupati Guntur Warangal Hubli Belgaum Belagavi Kolhapur Sangli Nanded Akola Amravati Jalgaon Ujjain').split()
} | {'new delhi', 'delhi ncr', 'navi mumbai', 'tamil nadu', 'west bengal', 'uttar pradesh', 'madhya pradesh', 'andhra pradesh', 'himachal pradesh',
     'jammu and kashmir', 'hubballi-dharwad', 'kalyan-dombivli', 'pimpri-chinchwad', 'vasai-virar', 'pan india', 'all india', 'india'}


def good_product(name: str) -> bool:
    low = name.lower().strip()
    return (4 <= len(name) <= 90 and low not in NAV_WORDS and low not in PLACE_NAMES and bool(re.search(r'[a-z]', low)) and not PRODUCT_NOISE.search(low)
            and '@' not in name and not name.endswith((':', '?', '!')))


def clean_person(name: str) -> str:
    """Drop words that are not part of a person's name; '' when what is left is not a name."""
    words = re.sub(r'^(Mr\.?|Ms\.?|Mrs\.?|Dr\.?|Shri)\s*', '', re.sub(r'\s+', ' ', name).strip()).split()
    while words and words[0].strip('.') in BAD_NAME_WORDS:
        words = words[1:]
    while words and words[-1].strip('.') in BAD_NAME_WORDS:
        words = words[:-1]
    if len(words) < 2 or any(w.strip('.') in BAD_NAME_WORDS or not re.fullmatch(r"[A-Za-z][A-Za-z.']*", w) for w in words):
        return ''
    return ' '.join(words)


def tidy(people_list: list[dict], products: list[dict]) -> tuple[list[dict], list[dict]]:
    """Re-apply the name and product filters to facts saved earlier."""
    out_people, seen = [], set()
    for p in people_list or []:
        name = clean_person(p.get('name', ''))
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out_people.append({**p, 'name': name})
    out_products, seen = [], set()
    for p in products or []:
        name = p.get('name', '')
        if good_product(name) and name.lower() not in seen:
            seen.add(name.lower())
            out_products.append(p)
    return out_people, out_products


def products_from(page: str, url: str, site: str) -> list[dict]:
    """Product names from links and headings on a listing page."""
    out, seen = [], set()
    candidates = []
    for href, label in LINK.findall(page):
        absolute = urljoin(url, htmllib.unescape(href))
        name = re.sub(r'\s+', ' ', htmllib.unescape(TAGS.sub(' ', label))).strip()
        if domain_of(absolute) != site:
            continue
        candidates.append((name, absolute))
    for h in re.findall(r'<h[2-4][^>]*>(.*?)</h[2-4]>', page, re.I | re.S):
        candidates.append((re.sub(r'\s+', ' ', htmllib.unescape(TAGS.sub(' ', h))).strip(), ''))
    for name, link in candidates:
        low = name.lower()
        if low in seen or not good_product(name):
            continue
        if link and not re.search(r'\.html?$|/product|/item|/p/|/shop/|/collections?/|/categor', link, re.I):
            continue
        seen.add(low)
        out.append({'name': name, 'category': '', 'specs': '', 'url': link})
    return out


def read(website: str, delay: float = 1.0, timeout: float = 12) -> dict:
    """Profile one supplier website. Returns a dict with status, the facts and the pages read."""
    site = domain_of(website)
    start = website if '//' in website else f'https://{website}'
    result = {'status': 'failed', 'website': start, 'domain': site, 'pages': []}
    try:
        client = httpx.Client(headers={'User-Agent': AGENT, 'Accept-Language': 'en-IN,en;q=0.8'}, timeout=httpx.Timeout(timeout, connect=8),
                              follow_redirects=True, verify=False)
    except Exception:
        return result
    with client:
        robots = RobotFileParser()
        base = f'{urlsplit(start).scheme}://{urlsplit(start).netloc}'
        try:
            r = client.get(base + '/robots.txt')
            robots.parse(r.text.splitlines() if r.status_code == 200 and len(r.content) < 500_000 else [])
        except httpx.HTTPError:
            robots.parse([])
        if not robots.can_fetch(ROBOT, start):
            result['status'] = 'robots'
            return result
        queue, pages, texts = [start], {}, []
        while queue and len(pages) < MAX_PAGES:
            url = queue.pop(0)
            if url in pages or not robots.can_fetch(ROBOT, url):
                continue
            try:
                r = client.get(url)
            except (httpx.HTTPError, ValueError):
                continue
            if r.status_code >= 400 or 'html' not in r.headers.get('content-type', 'text/html'):
                continue
            body = r.text[:1_500_000]
            pages[str(r.url)] = body
            if len(pages) == 1:
                site = domain_of(str(r.url)) or site
                links = [(urljoin(str(r.url), h), TAGS.sub(' ', l)) for h, l in LINK.findall(body)]
                own = [(u.split('#')[0], l) for u, l in links if domain_of(u) == site and u.startswith('http')]
                contact = [u for u, l in own if CONTACT.search(u) or CONTACT.search(l)]
                listing = [u for u, l in own if PRODUCTS.search(u) or PRODUCTS.search(l)]
                contact.sort(key=lambda u: 0 if re.search(r'contact|enquir', u, re.I) else 1)
                queue += list(dict.fromkeys(contact))[:3] + list(dict.fromkeys(listing))[:2]
            time.sleep(delay)
    if not pages:
        return result
    home_url, home = next(iter(pages.items()))
    found: dict = {}
    contacts_people, addr, pin, items = [], '', '', []
    for url, page in pages.items():
        t = text_of(page)
        texts.append(t)
        facts.merge(found, facts.extract(t, url, site))
        for m in re.finditer(r'href=["\']mailto:([^"\'?]+)', page, re.I):
            e = m.group(1).strip().lower()
            if facts.EMAIL_RE.fullmatch(e) and not facts.IGNORE_MAIL.search(e):
                facts.merge(found, {'emails': [{'email': e, 'kind': facts.business_email(e, site), 'source': url}]})
        for m in re.finditer(r'href=["\']tel:([^"\']+)', page, re.I):
            n = facts.normalise_phone(m.group(1))
            if n:
                facts.merge(found, {'phones': [{'phone': n, 'source': url}]})
        contacts_people += people(t, url)
        if not addr:
            addr, pin = address(t)
        if url != home_url or len(pages) == 1:
            items += products_from(page, url, site)
    if len(items) < 5:
        items += products_from(home, home_url, site)
    seen, products = set(), []
    for p in items:
        if p['name'].lower() not in seen:
            seen.add(p['name'].lower())
            products.append(p)
    names, unique_people = set(), []
    for p in contacts_people:
        if p['name'].lower() not in names:
            names.add(p['name'].lower())
            unique_people.append(p)
    all_text = '\n'.join(texts)
    result.update(status='read', company=company_name(home, site), pages=list(pages), types=business_types(all_text),
                  people=unique_people[:6], address=addr, pincode=pin, products=products[:60],
                  year=(m.group(1) if (m := re.search(r'(?:established|since|founded|incorporated)\s*(?:in)?\s*[:\-]?\s*((?:19|20)\d{2})', all_text, re.I)) else ''),
                  **{k: found.get(k, []) for k in ('gstins', 'fssai', 'certifications', 'emails', 'phones')})
    return result
