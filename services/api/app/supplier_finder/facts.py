"""Deterministic fact extraction for supplier leads. No AI: every value here is found in the page text with a pattern and checked.

- GSTIN: 15 characters, valid state code, PAN-shaped middle, and the official check digit (mod-36). A valid GSTIN proves the number is
  well formed, not that it is active; that needs the GST portal (which uses a captcha) or a paid verification service.
- FSSAI licence/registration: 14 digits starting 1 or 2, only when the word FSSAI or "Lic" appears nearby.
- Certifications: named standards (ISO 9001, ISO 22000, FSSC 22000, HACCP, BRCGS ...).
- Contacts: e-mail addresses and Indian phone numbers published on the page.
"""
import re

CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
STATES = {
    '01': 'Jammu and Kashmir', '02': 'Himachal Pradesh', '03': 'Punjab', '04': 'Chandigarh', '05': 'Uttarakhand', '06': 'Haryana', '07': 'Delhi',
    '08': 'Rajasthan', '09': 'Uttar Pradesh', '10': 'Bihar', '11': 'Sikkim', '12': 'Arunachal Pradesh', '13': 'Nagaland', '14': 'Manipur',
    '15': 'Mizoram', '16': 'Tripura', '17': 'Meghalaya', '18': 'Assam', '19': 'West Bengal', '20': 'Jharkhand', '21': 'Odisha', '22': 'Chhattisgarh',
    '23': 'Madhya Pradesh', '24': 'Gujarat', '25': 'Daman and Diu', '26': 'Dadra and Nagar Haveli and Daman and Diu', '27': 'Maharashtra',
    '28': 'Andhra Pradesh (old)', '29': 'Karnataka', '30': 'Goa', '31': 'Lakshadweep', '32': 'Kerala', '33': 'Tamil Nadu', '34': 'Puducherry',
    '35': 'Andaman and Nicobar Islands', '36': 'Telangana', '37': 'Andhra Pradesh', '38': 'Ladakh', '97': 'Other Territory', '99': 'Centre Jurisdiction',
}
CITY_STATE = {'mumbai': '27', 'pune': '27', 'nagpur': '27', 'thane': '27', 'navi mumbai': '27', 'nashik': '27', 'delhi': '07', 'new delhi': '07',
              'gurgaon': '06', 'gurugram': '06', 'faridabad': '06', 'noida': '09', 'ghaziabad': '09', 'lucknow': '09', 'bengaluru': '29', 'bangalore': '29',
              'mysuru': '29', 'mysore': '29', 'chennai': '33', 'coimbatore': '33', 'hyderabad': '36', 'secunderabad': '36', 'kolkata': '19',
              'ahmedabad': '24', 'surat': '24', 'vadodara': '24', 'rajkot': '24', 'jaipur': '08', 'kochi': '32', 'cochin': '32', 'thiruvananthapuram': '32',
              'goa': '30', 'panaji': '30', 'chandigarh': '04', 'indore': '23', 'bhopal': '23', 'visakhapatnam': '37', 'vijayawada': '37', 'patna': '10',
              'bhubaneswar': '21', 'guwahati': '18', 'ludhiana': '03', 'amritsar': '03', 'dehradun': '05', 'raipur': '22', 'ranchi': '20'}
GSTIN_RE = re.compile(r'\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b')
FSSAI_RE = re.compile(r'(?:FSSAI|F\.S\.S\.A\.I|Lic(?:ence|ense)?\.?\s*No)[^0-9]{0,40}\b([12]\d{13})\b', re.I)
EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}\b')
PHONE_RE = re.compile(r'(?<![\d+])(?:\+?91[\s-]?|0)?(?P<mobile>[6-9]\d{4}[\s-]?\d{5})(?!\d)'                          # mobile: 98200 12345
                      r'|(?<![\d+])(?:\+?91[\s-]?\(?0?|\(?0)(?P<std>\d{2,4})\)?[\s-]?(?P<local>\d{3,4}[\s-]?\d{4})(?!\d)')  # landline: 022-2833 4455
CERTS = [('ISO 9001', r'ISO\s*9001'), ('ISO 22000', r'ISO\s*22000'), ('FSSC 22000', r'FSSC\s*22000'), ('ISO 14001', r'ISO\s*14001'),
         ('ISO 45001', r'ISO\s*45001'), ('HACCP', r'\bHACCP\b'), ('BRCGS', r'\bBRC(?:GS)?\b'), ('GMP', r'\bGMP\b'), ('Halal', r'\bHalal\b'),
         ('Kosher', r'\bKosher\b'), ('India Organic / NPOP', r'\bNPOP\b|India Organic'), ('BIS', r'\bBIS\b(?:\s*(?:certified|licen[cs]e|mark))'),
         ('US FDA registered', r'\bU\.?S\.?\s*FDA\b'), ('FSC', r'\bFSC\b(?:\s*(?:certified|C\d{6}))?'), ('SEDEX / SMETA', r'\bSEDEX\b|\bSMETA\b'),
         ('MSME / Udyam', r'\bUdyam\b|UDYAM-[A-Z]{2}-\d{2}-\d{7}')]
ROLE_MAILBOXES = {'info', 'sales', 'contact', 'enquiry', 'enquiries', 'inquiry', 'business', 'support', 'export', 'exports', 'marketing', 'orders',
                  'office', 'mail', 'hello', 'care', 'customercare', 'trade', 'b2b', 'purchase', 'admin'}
NOT_FOR_SUPPLY = {'hr', 'careers', 'career', 'jobs', 'job', 'recruitment', 'hiring', 'resume', 'cv', 'grievance', 'legal', 'investor', 'investors',
                  'accounts', 'billing', 'payroll', 'compliance', 'dpo', 'press', 'media'}
FREE_MAIL = {'gmail.com', 'yahoo.com', 'yahoo.co.in', 'hotmail.com', 'outlook.com', 'rediffmail.com', 'live.com', 'icloud.com', 'protonmail.com'}
IGNORE_MAIL = re.compile(r'\.(png|jpe?g|gif|svg|webp|css|js)$|^(?:no-?reply|donotreply|privacy|abuse|webmaster|postmaster)@|example\.(?:com|org|net)$|sentry|wixpress', re.I)


def gstin_check_digit(first14):
    total = 0
    for i, ch in enumerate(first14):
        value = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += value // 36 + value % 36
    return CHARS[(36 - total % 36) % 36]


def gstin_status(gstin, expected_state=None):
    """{'gstin', 'valid', 'state', 'state_code', 'pan', 'state_matches', 'problem'}"""
    g = (gstin or '').strip().upper()
    out = {'gstin': g, 'valid': False, 'state_code': g[:2], 'state': STATES.get(g[:2], ''), 'pan': g[2:12] if len(g) == 15 else '', 'state_matches': None, 'problem': ''}
    if not GSTIN_RE.fullmatch(g): out['problem'] = 'Not in GSTIN format'; return out
    if g[:2] not in STATES: out['problem'] = 'Unknown state code'; return out
    if gstin_check_digit(g[:14]) != g[14]: out['problem'] = 'Check digit does not match (mistyped or invented number)'; return out
    out['valid'] = True
    if expected_state: out['state_matches'] = g[:2] == expected_state
    return out


def state_for_area(area):
    a = (area or '').strip().lower()
    if not a: return None
    for city, code in CITY_STATE.items():
        if city in a: return code
    for code, name in STATES.items():
        if name.lower() in a: return code
    return None


def business_email(email, site_domain):
    """'business' when on the company's own domain or a role mailbox; 'personal' otherwise (kept, but marked)."""
    local, _, domain = email.lower().partition('@')
    if re.sub(r'[^a-z]', '', local) in NOT_FOR_SUPPLY: return 'other'   # hr@, careers@, accounts@ ... are not for supplier enquiries
    own = bool(site_domain) and (domain == site_domain or domain.endswith('.' + site_domain))
    if own or local in ROLE_MAILBOXES: return 'business'
    return 'personal' if domain in FREE_MAIL else 'other'


def normalise_phone(raw):
    digits = re.sub(r'\D', '', raw)
    if digits.startswith('91') and len(digits) == 12: digits = digits[2:]
    if digits.startswith('0') and len(digits) == 11: digits = digits[1:]
    if len(digits) != 10: return None
    return f'+91 {digits[:5]} {digits[5:]}' if digits[0] in '6789' else f'+91 {digits}'


def extract(text, url, site_domain='', expected_state=None):
    """Facts found on one page, each tagged with the page it came from."""
    upper = text.upper()
    gstins = [{**gstin_status(g, expected_state), 'source': url} for g in dict.fromkeys(GSTIN_RE.findall(upper))]
    fssai = [{'number': n, 'source': url} for n in dict.fromkeys(FSSAI_RE.findall(text))]
    certs = [{'name': name, 'source': url} for name, pattern in CERTS if re.search(pattern, text, re.I)]
    emails = []
    for e in dict.fromkeys(m.group(0).strip('.').lower() for m in EMAIL_RE.finditer(text)):
        if IGNORE_MAIL.search(e): continue
        emails.append({'email': e, 'kind': business_email(e, site_domain), 'source': url})
    phones = []
    for m in PHONE_RE.finditer(text):
        if m.group('mobile'): n = normalise_phone(m.group('mobile'))
        else:
            std, local = m.group('std'), re.sub(r'\D', '', m.group('local'))
            n = f'+91 {std} {local}' if len(std) + len(local) == 10 else None
        if n and n not in [p['phone'] for p in phones]: phones.append({'phone': n, 'source': url})
    return {'gstins': gstins, 'fssai': fssai, 'certifications': certs, 'emails': emails[:10], 'phones': phones[:10]}


def merge(into, found):
    """Combine facts from several pages of one company; first source wins for duplicates."""
    keys = {'gstins': 'gstin', 'fssai': 'number', 'certifications': 'name', 'emails': 'email', 'phones': 'phone'}
    for field, key in keys.items():
        have = {item[key] for item in into.setdefault(field, [])}
        for item in found.get(field, []):
            if item[key] not in have: into[field].append(item); have.add(item[key])
    return into
