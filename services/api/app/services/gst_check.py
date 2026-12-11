"""Automatic GSTIN check through Cashfree Secure ID ("Verify GSTIN", POST {base}/gstin).

The GST portal itself has no public API (its search needs a captcha), so licensed providers are the supported route.
Cashfree accepts calls only from IP addresses whitelisted in its dashboard; when a Public Key is enabled there,
each call also carries an x-cf-signature (client id and time, encrypted with that key).

check() never raises: it returns a result whose 'outcome' says what a person should do next.
  verified       GSTIN active on the register and the legal name matches
  name_mismatch  active, but the registered legal name differs from the one given
  inactive       on the register but not active (cancelled, suspended ...)
  not_found      not on the GST register
  unavailable    the check could not run (not set up, rejected credentials, no balance, provider down)"""
import base64
import logging
import re
import time
from functools import lru_cache
import httpx
from app.core.config import get_settings
from app.db.models import utcnow

logger = logging.getLogger(__name__)
BASES = {'production': 'https://api.cashfree.com/verification', 'sandbox': 'https://sandbox.cashfree.com/verification'}
NOISE = re.compile(r'\b(M/?S|MESSRS|THE|PRIVATE|PVT|LIMITED|LTD|LLP|CO|COMPANY|AND|INDIA|OPC|PROPRIETOR|PROP)\b')
PROBLEMS = {'authentication_failed': 'Cashfree rejected the client ID and secret.', 'ip_validation_failed': "This server's IP address is not whitelisted in Cashfree.",
            'insufficient_balance': 'The Cashfree verification balance is used up.', 'x-client-secret_value_invalid': 'Test credentials were used against production (or the reverse).'}


def configured():
    s = get_settings()
    return bool(s.cashfree_client_id and s.cashfree_client_secret)


def normalise(name):
    """Upper case, without punctuation or words like Private Limited, so 'ABC Pvt. Ltd.' and 'A.B.C. PRIVATE LIMITED' compare equal."""
    text = re.sub(r'(?<![A-Z])M\s*/\s*S(?![A-Z])', ' ', (name or '').upper().replace('&', ' AND ').replace('.', ''))
    text = re.sub(r'[^A-Z0-9 ]', ' ', text)
    return ' '.join(NOISE.sub(' ', text).split())


def same_name(a, b):
    x, y = normalise(a), normalise(b)
    if not x or not y: return False
    if x == y or x.replace(' ', '') == y.replace(' ', ''): return True
    wx, wy = set(x.split()), set(y.split())
    return len(wx & wy) / len(wx | wy) >= 0.8


@lru_cache(maxsize=1)
def _public_key(path, password):
    from cryptography.hazmat.primitives import serialization
    data = open(path, 'rb').read()
    try: return serialization.load_pem_public_key(data)
    except ValueError: return serialization.load_pem_private_key(data, password=password.encode() or None).public_key()


def signature():
    """x-cf-signature: '<client id>.<unix time>' encrypted with RSA-OAEP (SHA-1) and the Cashfree public key, Base64. Valid 5 minutes."""
    s = get_settings()
    if not s.cashfree_public_key_path: return None
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    key = _public_key(s.cashfree_public_key_path, s.cashfree_public_key_password)
    sealed = key.encrypt(f'{s.cashfree_client_id}.{int(time.time())}'.encode(), padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None))
    return base64.b64encode(sealed).decode()


def check(gstin, legal_name, trade_name='', transport=None):
    s = get_settings()
    out = {'outcome': 'unavailable', 'provider': 'cashfree', 'checked_at': utcnow().isoformat(), 'problem': ''}
    if not configured():
        out['problem'] = 'Automatic GST checks are not set up (CASHFREE_CLIENT_ID and CASHFREE_CLIENT_SECRET).'; return out
    headers = {'x-client-id': s.cashfree_client_id, 'x-client-secret': s.cashfree_client_secret, 'Content-Type': 'application/json'}
    try:
        sig = signature()
        if sig: headers['x-cf-signature'] = sig
        with httpx.Client(timeout=20, transport=transport) as client:
            r = client.post(f"{BASES.get(s.cashfree_environment, BASES['sandbox'])}/gstin", headers=headers, json={'GSTIN': gstin})
    except Exception as e:   # network, signature key file
        logger.warning('GST check could not reach Cashfree: %s', type(e).__name__)
        out['problem'] = 'Cashfree could not be reached. Check again later.'; return out
    try: body = r.json()
    except ValueError: body = {}
    if r.status_code != 200:
        code = body.get('code', '')
        out['problem'] = PROBLEMS.get(code, f"Cashfree answered {r.status_code}{': ' + body.get('message', '')[:200] if body.get('message') else ''}.")
        if r.status_code >= 500 or r.status_code == 429: out['problem'] = 'Cashfree is busy or could not check now. Check again later.'
        return out
    status = (body.get('gst_in_status') or '').strip()
    out.update(reference_id=body.get('reference_id'), legal_name=body.get('legal_name_of_business', ''), trade_name=body.get('trade_name_of_business', ''),
               gst_status=status, registered_on=body.get('date_of_registration', ''), taxpayer_type=body.get('taxpayer_type', ''),
               constitution=body.get('constitution_of_business', ''), state=(body.get('principal_place_split_address') or {}).get('state', ''),
               address=body.get('principal_place_address', ''), message=body.get('message', ''))
    exists = body.get('valid') is not False and 'doesn' not in (body.get('message') or '').lower() and bool(out['legal_name'] or status)
    if not exists: out['outcome'] = 'not_found'; out['problem'] = 'This GSTIN is not on the GST register.'
    elif status.lower() != 'active': out['outcome'] = 'inactive'; out['problem'] = f'The GST register shows this GSTIN as {status or "not active"}.'
    elif same_name(legal_name, out['legal_name']) or (out['trade_name'] and same_name(legal_name, out['trade_name'])):
        out['outcome'] = 'verified'; out['name_matched'] = True
    else: out['outcome'] = 'name_mismatch'; out['problem'] = f"The GST register names this business “{out['legal_name']}”, not “{legal_name}”."
    return out
