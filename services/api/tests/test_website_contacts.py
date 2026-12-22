"""Reading contact details from a place's own website: what is kept, what is dropped, and that only empty fields are filled."""
from types import SimpleNamespace
from datetime import datetime, timezone
from app.market_data import website_contacts as w

PAGE = """<html><head><script>var x = "tracker@sentry.io";</script></head><body>
<a href="mailto:Reservations@HotelBlue.in?subject=Hi">Mail us</a> <a href="tel:+91-98200 12345">Call</a>
<p>Sales: sales@hotelblue.in, owner: blueowner@gmail.com, designed by studio@webagency.com, logo@2x.png</p>
<span class="__cf_email__" data-cfemail="%s">[email protected]</span>
<p>Front desk 022 2345 6789. Booked 12/05/2024, GSTIN 27AAAAA0000A1Z5</p>
<a href="/contact-us/">Contact us</a> <a href="https://facebook.com/hotelblue">Facebook</a> <a href="/rooms">Rooms</a></body></html>"""


def cf(address, key=0x42):
    return f'{key:02x}' + ''.join(f'{ord(ch) ^ key:02x}' for ch in address)


def test_extract_keeps_own_and_personal_emails_and_indian_phones():
    emails, phones, links = w.extract(PAGE % cf('events@hotelblue.in'), 'hotelblue.in')
    assert set(emails) == {'reservations@hotelblue.in', 'sales@hotelblue.in', 'blueowner@gmail.com', 'events@hotelblue.in'}
    assert phones == ['+91 98200 12345']   # landlines are only used when no mobile is shown
    assert '/contact-us/' in links and '/rooms' not in links


def test_landline_used_when_no_mobile_and_junk_numbers_dropped():
    _, phones, _ = w.extract('<p>Call 022 2345 6789 or 00800 018 388 ext 1234567890</p>', 'x.in')
    assert '02223456789' in phones and not any(p.startswith('00') for p in phones)
    assert w.phone_key('+91 98200 12345') == w.phone_key('098200 12345') == '+91 98200 12345'
    assert w.phone_key('0000000000') == '' and w.phone_key('12345') == ''


def test_social_and_listing_sites_are_skipped():
    assert w.read_site('https://www.facebook.com/somehotel')['status'] == 'skipped'
    assert w.read_site('zomato.com/mumbai/x')['status'] == 'skipped'
    assert w.skipped_site('') and not w.skipped_site('hotelblue.in')


def test_apply_only_fills_empty_fields():
    now = datetime.now(timezone.utc)
    result = {'status': 'found', 'emails': ['me@gmail.com', 'info@hotelblue.in'], 'phones': ['+91 98200 12345']}
    empty = SimpleNamespace(email='', phone='', website='https://hotelblue.in', email_status='invalid', email_checked_at=now, contacts_from='',
                            website_status='', website_checked_at=None)
    assert w.apply(empty, result, now)
    assert empty.email == 'info@hotelblue.in, me@gmail.com' and empty.email_status == '' and empty.phone == '+91 98200 12345'
    assert empty.contacts_from == 'website: email + phone' and empty.website_status == 'found'
    full = SimpleNamespace(email='old@x.in', phone='022 1', website='https://hotelblue.in', email_status='valid', email_checked_at=now, contacts_from='',
                           website_status='', website_checked_at=None)
    assert not w.apply(full, result, now)
    assert full.email == 'old@x.in' and full.phone == '022 1' and full.contacts_from == '' and full.website_checked_at == now
