"""Automatic GSTIN check (Cashfree) and approval when it passes. Cashfree is never called: a stand-in answers."""
import base64
import json
import httpx
import pytest
from app.core.config import get_settings
from app.services import gst_check
from test_reclaim_registration import API, apply_as_provider, decide, register, rc  # noqa: F401  (rc is a fixture)

ACTIVE = {'reference_id': 19, 'GSTIN': '27AAKCT1234A1ZR', 'legal_name_of_business': 'BUSINESS 1 PRIVATE LIMITED', 'trade_name_of_business': 'BIZ 1',
          'date_of_registration': '2019-07-01', 'taxpayer_type': 'Regular', 'constitution_of_business': 'Private Limited Company', 'gst_in_status': 'Active',
          'principal_place_split_address': {'state': 'Maharashtra'}, 'principal_place_address': 'Fort, Mumbai 400001', 'valid': True, 'message': 'GSTIN Exists'}


@pytest.fixture
def cashfree(monkeypatch):
    s = get_settings()
    for k, v in {'cashfree_client_id': 'CF-test-id', 'cashfree_client_secret': 'test-secret', 'cashfree_environment': 'sandbox', 'cashfree_public_key_path': ''}.items():
        monkeypatch.setattr(s, k, v)
    seen = []
    def answer(status, body):
        def handler(request):
            seen.append(request); return httpx.Response(status, json=body)
        return httpx.MockTransport(handler)
    return seen, answer


@pytest.mark.parametrize('a, b, same', [('ABC Packaging Pvt. Ltd.', 'A.B.C. PACKAGING PRIVATE LIMITED', True), ('M/s Sharma & Sons', 'SHARMA AND SONS', True),
                                        ('Sunrise Hotels LLP', 'SUNRISE HOTELS', True), ('Sunrise Hotels', 'Moonlight Hotels', False), ('', 'X', False)])
def test_names_compare_without_punctuation_or_company_words(a, b, same):
    assert gst_check.same_name(a, b) is same


def test_not_set_up_means_manual():
    assert gst_check.check('27AAKCT1234A1ZR', 'X')['outcome'] == 'unavailable'


def test_register_answers(cashfree):
    seen, answer = cashfree
    r = gst_check.check('27AAKCT1234A1ZR', 'Business 1 Pvt Ltd', transport=answer(200, ACTIVE))
    assert r['outcome'] == 'verified' and r['legal_name'] == 'BUSINESS 1 PRIVATE LIMITED' and r['state'] == 'Maharashtra'
    request = seen[-1]
    assert str(request.url) == 'https://sandbox.cashfree.com/verification/gstin' and request.headers['x-client-id'] == 'CF-test-id'
    assert json.loads(request.content) == {'GSTIN': '27AAKCT1234A1ZR'}
    assert gst_check.check('27AAKCT1234A1ZR', 'Biz 1', transport=answer(200, ACTIVE))['outcome'] == 'verified'          # the trade name also counts
    assert gst_check.check('27AAKCT1234A1ZR', 'Other Traders', transport=answer(200, ACTIVE))['outcome'] == 'name_mismatch'
    assert gst_check.check('27AAKCT1234A1ZR', 'Business 1', transport=answer(200, {**ACTIVE, 'gst_in_status': 'Cancelled'}))['outcome'] == 'inactive'
    assert gst_check.check('22ABCDE1234F1Z5', 'X', transport=answer(200, {'reference_id': 20, 'GSTIN': '22ABCDE1234F1Z5', 'message': "GSTIN Doesn't Exist"}))['outcome'] == 'not_found'
    ip = gst_check.check('27AAKCT1234A1ZR', 'X', transport=answer(403, {'type': 'authentication_error', 'code': 'ip_validation_failed', 'message': 'IP not whitelisted'}))
    assert ip['outcome'] == 'unavailable' and 'whitelisted' in ip['problem']
    assert gst_check.check('27AAKCT1234A1ZR', 'X', transport=answer(500, {'code': 'verification_failed'}))['outcome'] == 'unavailable'
    assert 'test-secret' not in json.dumps(r)                                                                             # nothing secret is kept


def test_signature_when_a_public_key_is_set(cashfree, tmp_path, monkeypatch):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    seen, answer = cashfree
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048); pem = tmp_path / 'cashfree.pem'
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setattr(get_settings(), 'cashfree_public_key_path', str(pem)); gst_check._public_key.cache_clear()
    gst_check.check('27AAKCT1234A1ZR', 'Business 1', transport=answer(200, ACTIVE))
    plain = key.decrypt(base64.b64decode(seen[-1].headers['x-cf-signature']), padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None)).decode()
    assert plain.startswith('CF-test-id.') and plain.split('.')[1].isdigit()


def outcome(monkeypatch, result):
    monkeypatch.setattr(gst_check, 'check', lambda *a, **k: {'outcome': result, 'provider': 'cashfree', 'problem': '' if result == 'verified' else 'Name differs',
                                                              'legal_name': 'BUSINESS 1 PRIVATE LIMITED', 'gst_status': 'Active'})


def test_a_business_with_a_clean_gst_check_is_approved_to_offer_services(client, rc, monkeypatch):
    outcome(monkeypatch, 'verified')
    body, h = register(client, rc, holder='business')
    assert client.get(f'{API}/portal/me', headers=h).json()['account']['provider_status'] == 'none'      # registering alone approves nothing
    assert apply_as_provider(client, rc, h, pan='ABCCK1234L', documents=('pan',)).json()['provider_status'] == 'approved'
    assert client.get(f'{API}/portal/work', headers=h).status_code == 200
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    detail = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    assert detail['gst_outcome'] == 'verified' and detail['gst_confirmed_at'] and detail['review_note'].startswith('Approved automatically')
    assert [x['action'] for x in detail['history']][-2:] == ['account.gst_checked', 'account.decision.auto_approve'] and detail['history'][-1]['by'] == ''


def test_people_and_flagged_businesses_wait_for_a_person(client, rc, monkeypatch):
    outcome(monkeypatch, 'verified')
    body, h = register(client, rc)                                                                       # a person: always reviewed
    assert apply_as_provider(client, rc, h).json()['provider_status'] == 'pending'
    outcome(monkeypatch, 'name_mismatch')
    body, h = register(client, rc, holder='business', n=2)
    assert apply_as_provider(client, rc, h, pan='ABCCK1234M', documents=('pan',)).json()['provider_status'] == 'pending'
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    detail = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    assert detail['history'][-1]['note'] == 'Name differs'
    assert decide(client, rc, ident, 'approve').json()['error']['code'] == 'gst_not_confirmed'
    outcome(monkeypatch, 'verified')
    after = client.post(f'{API}/admin/accounts/{ident}/gst-check', headers=rc['h']['reviewer'], json={}).json()
    assert after['provider_status'] == 'approved' and after['history'][-2]['by'] == 'Reviewer'
    setup = client.get(f'{API}/admin/setup', headers=rc['h']['manager']).json()['settings']
    assert client.put(f'{API}/admin/settings', headers=rc['h']['manager'], json={**setup, 'auto_approve': False}).status_code == 200
    body, h = register(client, rc, holder='business', n=3)
    assert apply_as_provider(client, rc, h, pan='ABCCK1234N', documents=('pan',)).json()['provider_status'] == 'pending'
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    assert decide(client, rc, ident, 'approve').json()['provider_status'] == 'approved'                 # verified: no tick needed
