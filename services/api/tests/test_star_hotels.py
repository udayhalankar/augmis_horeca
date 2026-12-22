"""Official star classifications land on the right hotel, never on a restaurant inside it, and unmatched hotels are added."""
from sqlalchemy import select
from app.market_data import models as m
from app.market_data.star_hotels import load, rank, similar, unit_name


def test_rank_and_name_rules():
    assert [rank(c) for c in ('5-Star Deluxe', '4-Star with Alcohol', '3-Star', 'Heritage Grand', 'B&B-Gold', 'Homestay-Silver')] == [5, 4, 3, 5, 0, 0]
    assert similar('Sofitel Mumbai BKC', 'BKC') == 0 and similar('The Westin Mumbai Powai Lake', 'Westin Mumbai Powai Lake') == 1
    assert unit_name('Chalet Hotels Ltd : Unit - The Westin Powai') == 'The Westin Powai'


def test_classified_hotels_match_hotels_fill_empty_contacts_and_add_the_rest(db, accounts):
    company = accounts['owner'].company_id
    hotel = m.MarketOutlet(company_id=company, source_id='OVT-x1', name='Hotel Blue Lagoon', kind='hotel', city='Testpur', pincode='999001', phone='022 1')
    bar = m.MarketOutlet(company_id=company, source_id='OVT-x2', name='Lagoon Bar - Hotel Blue Lagoon', kind='bar', city='Testpur', pincode='999001')
    db.add_all([hotel, bar]); db.commit()
    rows = [{'name': 'Blue Lagoon Hotel', 'pincode': '999001', 'class': '5-Star Deluxe', 'phone': '9876543210', 'email': 'GM@BlueLagoon.in', 'website': 'bluelagoon.in'},
            {'name': 'Sea Breeze Resort', 'pincode': '999001', 'class': '3-Star', 'city': 'Testpur', 'state': 'Goa', 'phone': '9876500000', 'email': ''},
            {'name': 'Cosy B&B', 'pincode': '999002', 'class': 'B&B-Silver', 'email': 'cosy@example.in'}]
    stats = load(db, company, rows, log=lambda *_: None)
    assert stats['matched'] == 1 and stats['added'] == 2
    db.refresh(hotel); db.refresh(bar)
    assert (hotel.star_class, hotel.star_rank, hotel.phone, hotel.email, hotel.website) == ('5-Star Deluxe', 5, '022 1', 'gm@bluelagoon.in', 'https://bluelagoon.in')
    assert bar.star_class == '' and bar.star_rank == 0
    new = db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.company_id == company, m.MarketOutlet.name == 'Sea Breeze Resort'))
    assert new.source_id.startswith('NIDHI-') and new.star_rank == 3 and new.kind == 'hotel' and new.phone == '+91 98765 00000'
    # Loading the same list again changes nothing and adds nothing.
    assert load(db, company, rows, log=lambda *_: None).get('added', 0) == 0


def test_registered_units_are_added_but_never_replace_a_classification(client, db, accounts):
    from app.market_data.star_hotels import registered_rows
    company = accounts['owner'].company_id
    starred = m.MarketOutlet(company_id=company, source_id='OVT-r1', name='Hotel Palm Grove', kind='hotel', city='Testpur', pincode='999011',
                             star_class='4-Star', star_rank=4)
    db.add(starred); db.commit()
    directory = [{'name': 'Palm Grove Hotel', 'pincode': '999011', 'type': 'Hotel', 'phone': '9876511111', 'email': 'stay@palmgrove.in'},
                 {'name': 'Old Fort Haveli', 'pincode': '999011', 'type': 'Heritage', 'city': 'Testpur', 'phone': '9876522222', 'email': ''},
                 {'name': 'Granny Homestay', 'pincode': '999011', 'type': 'Homestay', 'phone': '9876533333'}]
    rows = registered_rows(directory)
    assert [r['class'] for r in rows] == ['Registered: Hotel', 'Registered: Heritage']   # homestays are left out
    assert rank('Registered: Heritage') == 0
    load(db, company, rows, log=lambda *_: None)
    db.refresh(starred)
    assert (starred.star_class, starred.star_rank, starred.email) == ('4-Star', 4, 'stay@palmgrove.in')
    fort = db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.company_id == company, m.MarketOutlet.name == 'Old Fort Haveli'))
    assert fort.star_class == 'Registered: Heritage' and fort.star_rank == 0 and fort.url.endswith('/directory')
    from tests.test_market_data import as_user
    as_user(client, accounts)
    names = lambda stars: [p['name'] for p in client.get('/api/v1/market-data/outlets', params={'stars': stars, 'city': 'Testpur'}).json()['items']]
    assert 'Old Fort Haveli' in names('registered') and 'Old Fort Haveli' not in names('classified') and 'Hotel Palm Grove' in names('classified')
