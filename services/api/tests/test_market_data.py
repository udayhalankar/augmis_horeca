import io
import zipfile
from sqlalchemy import select
from test_foundation import sign_in


def as_user(client, accounts, key='owner'):
    client.headers['Authorization'] = 'Bearer ' + sign_in(client, accounts, key)['access_token']
from app.market_data import models as m
from app.market_data.sheets import read_rows

OFFICE_HEADER = ['CircleName', 'RegionName', 'DivisionName', 'OfficeName', 'Pincode', 'OfficeType', 'Delivery', 'District', 'StateName', 'Latitude', 'Longitude']


def xlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    """A minimal workbook: shared strings for text, numbers inline, several sheets."""
    strings: list[str] = []

    def cell(col: int, row: int, value: object) -> str:
        ref = chr(65 + col) + str(row)
        if value is None:
            return ''
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"><v>{value}</v></c>'
        strings.append(str(value).replace('&', '&amp;').replace('<', '&lt;'))
        return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'

    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    parts, book, rels = {}, [], []
    for i, (name, rows) in enumerate(sheets.items(), 1):
        body = ''.join(f'<row r="{r}">' + ''.join(cell(c, r, v) for c, v in enumerate(row)) + '</row>' for r, row in enumerate(rows, 1))
        parts[f'xl/worksheets/sheet{i}.xml'] = f'<worksheet {ns}><sheetData>{body}</sheetData></worksheet>'
        book.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
        rels.append(f'<Relationship Id="rId{i}" Type="worksheet" Target="worksheets/sheet{i}.xml"/>')
    parts['xl/workbook.xml'] = f'<workbook {ns}><sheets>{"".join(book)}</sheets></workbook>'
    parts['xl/_rels/workbook.xml.rels'] = f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(rels)}</Relationships>'
    parts['xl/sharedStrings.xml'] = f'<sst {ns}>' + ''.join(f'<si><t>{s}</t></si>' for s in strings) + '</sst>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)
    return out.getvalue()


def office(name, pin, district='ANANTAPUR', lat=14.5689):
    return ['Andhra Pradesh Circle', 'Kurnool Region', 'Hindupur Division', name, pin, 'BO', 'Delivery', district, 'ANDHRA PRADESH', lat, 77.85624]


def test_reader_finds_the_sheet_with_the_columns_and_keeps_empty_cells_in_place():
    data = xlsx({'Notes': [['Item', 'Price'], ['Cups', '₹10 & more']], 'pincode': [OFFICE_HEADER, office('Peddakotla B.O', 515631), office('No Lat B.O', 515632, lat='NA')]})
    sheet, rows = read_rows(data, 'book.xlsx', {'officename', 'pincode'})
    rows = list(rows)
    assert sheet == 'pincode' and len(rows) == 2
    assert rows[0]['officename'] == 'Peddakotla B.O' and rows[0]['pincode'] == 515631 and rows[0]['latitude'] == 14.5689
    assert rows[1]['latitude'] == 'NA'


def test_owner_uploads_post_offices_and_a_second_upload_updates_them(client, accounts, db):
    as_user(client, accounts)
    first = xlsx({'pincode': [OFFICE_HEADER, office('Peddakotla B.O', 515631), office('Peddakotla B.O', 515631), office('Bad', 'ABC'), office('Kotuvalli SO', 673572, 'KOZHIKODE')]})
    r = client.post('/api/v1/market-data/post-offices/import', files={'file': ('hotelsupplies.xlsx', first)})
    assert r.status_code == 200, r.text
    assert r.json() == {'sheet': 'pincode', 'saved': 2, 'skipped': 1}
    row = db.scalar(select(m.PostOffice).where(m.PostOffice.pincode == '515631'))
    assert (row.district, row.state, row.office_type) == ('Anantapur', 'Andhra Pradesh', 'BO')
    again = 'CircleName,OfficeName,Pincode,District,StateName,Latitude,Longitude\nAP,Peddakotla B.O,515631,ANANTAPURAMU,ANDHRA PRADESH,14.6,77.9\n'
    assert client.post('/api/v1/market-data/post-offices/import', files={'file': ('pins.csv', again.encode())}).json()['saved'] == 1
    db.expire_all()
    assert db.scalar(select(m.PostOffice).where(m.PostOffice.pincode == '515631')).district == 'Anantapuramu'
    summary = client.get('/api/v1/market-data/summary').json()['post_offices']
    assert summary['offices'] >= 2 and summary['pincodes'] >= 2
    assert client.get('/api/v1/market-data/post-offices', params={'q': '5156'}).json()[0]['office_name'] == 'Peddakotla B.O'


def test_unreadable_or_wrong_files_are_refused(client, accounts):
    as_user(client, accounts)
    r = client.post('/api/v1/market-data/post-offices/import', files={'file': ('x.xlsx', b'not a workbook')})
    assert r.status_code == 422
    r = client.post('/api/v1/market-data/post-offices/import', files={'file': ('x.xlsx', xlsx({'Sheet1': [['Item', 'Price']]}))})
    assert r.status_code == 422 and 'officename' in r.text


def test_only_the_owner_uploads_post_offices(client, accounts):
    as_user(client, accounts, 'field')
    r = client.post('/api/v1/market-data/post-offices/import', files={'file': ('p.csv', b'OfficeName,Pincode\nA,515631\n')})
    assert r.status_code == 403


def row(source, name='Hotel Lavanya', **extra):
    return {'id': source, 'name': name, 'kind': 'restaurant', 'cuisines': 'indian', 'diet': '', 'locality': 'Acharapakkam', 'city': 'Chennai',
            'state': 'Tamil Nadu', 'pincode': '603319', 'address': 'No 150, Cheyyur Road', 'lat': '12.433674', 'lon': '79.838303',
            'hours': 'Mo-Su 10:00-22:00', 'cost_for_two': '500', 'price_band': '2', 'menu_items': '', 'url': 'https://example.com/r', **extra}


def test_restaurant_batches_are_saved_per_company_and_updated_by_id(client, accounts, db):
    as_user(client, accounts)
    r = client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('IRR-1'), row('IRR-2', 'DEATS CAFÉ', pincode='', cost_for_two='n/a'), row('', 'No id')]})
    assert r.json()['saved'] == 2 and r.json()['skipped'] == 1
    cafe = db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.source_id == 'IRR-2'))
    assert cafe.pincode is None and cafe.cost_for_two is None and cafe.name == 'DEATS CAFÉ'
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('IRR-1', 'Hotel Lavanya Grand')]})
    db.expire_all()
    assert db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.source_id == 'IRR-1')).name == 'Hotel Lavanya Grand'
    summary = client.get('/api/v1/market-data/summary').json()
    assert summary['outlet_total'] == 2 and summary['outlets'][0] == {**summary['outlets'][0], 'city': 'Chennai', 'count': 2, 'with_pincode': 1}
    assert client.get('/api/v1/market-data/outlets', params={'q': 'lavanya'}).json()['total'] == 1
    as_user(client, accounts, 'other')
    assert client.get('/api/v1/market-data/summary').json()['outlet_total'] == 0


def test_sales_executive_cannot_upload_restaurants(client, accounts):
    as_user(client, accounts, 'field')
    assert client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('IRR-9')]}).status_code == 403


def test_missing_pincodes_are_filled_from_the_address_or_nearby_places_and_kept_on_reupload(client, accounts, db):
    as_user(client, accounts)
    db.add_all([m.PostOffice(pincode='603319', office_name='Pytest Keelmaruvathur'), m.PostOffice(pincode='603301', office_name='Pytest Acharapakkam')])
    db.commit()
    near = [row(f'N{i}', lat=str(12.4300 + i * 0.0003), lon='79.8300', pincode='603301') for i in range(9)]
    targets = [row('A1', pincode='', address='Main Road, Tamil Nadu 603319', lat='12.4301', lon='79.8301'),   # address wins over neighbours
               row('B1', pincode='', address='Next to the bus stand', lat='12.4302', lon='79.8302'),           # neighbours agree
               row('C1', pincode='', address='Far away', lat='13.5', lon='80.5'),                              # nobody nearby
               row('D1', 'Hotel Saravana', pincode='', address='Wrong pin 999999 here', lat='13.5', lon='80.5')]                 # not a real pincode
    client.post('/api/v1/market-data/outlets/batch', json={'rows': near + targets})
    r = client.post('/api/v1/market-data/outlets/fill-pincodes')
    assert r.status_code == 200, r.text
    assert r.json() == {'from_address': 1, 'from_nearby': 1, 'left_empty': 2, 'merged': 0}
    db.expire_all()
    got = {o.source_id: (o.pincode, o.pincode_source, o.pincode_confidence) for o in db.scalars(select(m.MarketOutlet).where(m.MarketOutlet.source_id.in_(['A1', 'B1', 'C1', 'N0'])))}
    assert got['A1'] == ('603319', 'address', None) and got['B1'] == ('603301', 'nearby', 100)
    assert got['C1'] == (None, '', None) and got['N0'] == ('603301', 'file', None)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('B1', pincode='', lat='12.4302', lon='79.8302')]})
    db.expire_all()
    assert db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.source_id == 'B1')).pincode == '603301'
    city = client.get('/api/v1/market-data/summary').json()['outlets'][0]
    assert (city['from_address'], city['from_nearby']) == (1, 1)


def test_duplicate_outlets_are_merged_keeping_the_most_complete_record(client, accounts, db):
    as_user(client, accounts)
    rows = [row('DUP-1', 'Sri Krishna Sweets', pincode='', hours='', cuisines='', lat='12.5000', lon='79.9000'),     # less complete
            row('DUP-2', 'SRI KRISHNA  SWEETS.', lat='12.50001', lon='79.90002'),                                   # same outlet, most complete
            row('DUP-3', 'Sri Krishna Sweets', lat='12.5100', lon='79.9000'),                                       # another branch 1 km away
            row('HIN-1', 'श्री कृष्ण मिष्ठान', lat='12.5200', lon='79.9000'),                                         # names in other scripts
            row('HIN-2', 'राम भोजनालय', lat='12.5200', lon='79.9000'),                                               # differ: both kept
            row('HIN-3', 'राम भोजनालय', pincode='', lat='12.5200', lon='79.9000')]                                  # same as HIN-2
    client.post('/api/v1/market-data/outlets/batch', json={'rows': rows})
    r = client.post('/api/v1/market-data/outlets/fill-pincodes')
    assert r.status_code == 200, r.text
    assert r.json()['merged'] == 2
    db.expire_all()
    left = set(db.scalars(select(m.MarketOutlet.source_id).where(m.MarketOutlet.source_id.in_([x['id'] for x in rows]), m.MarketOutlet.is_active)))
    assert left == {'DUP-2', 'DUP-3', 'HIN-1', 'HIN-2'}
    # Duplicates are archived, not erased.
    assert set(db.scalars(select(m.MarketOutlet.source_id).where(m.MarketOutlet.source_id.in_([x['id'] for x in rows]), ~m.MarketOutlet.is_active))) == {'DUP-1', 'HIN-3'}


def test_places_list_filters_by_city_type_and_search_and_names_the_source(client, accounts):
    as_user(client, accounts)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [
        row('IRR-L1', 'Lake View Cafe', kind='cafe', city='Testpur', cuisines='Coffee', url='https://indiarestros.com/p/1'),
        row('OVT-L2', 'Hotel Testpur Residency', kind='hotel', city='Testpur', phones='+91 80 1234 5678; call 9876543210', email='Stay@Residency.IN',
            website='https://residency.example'),
        row('OVT-L3', 'Testpur Caterers', kind='catering', city='Testpur', pincode='999001'),
        row('U-L4', 'Other Town Diner', kind='restaurant', city='Elsewhere')]})
    r = client.get('/api/v1/market-data/outlets?city=Testpur')
    assert r.status_code == 200, r.text
    out = r.json()
    assert out['total'] == 3 and {k['kind']: k['count'] for k in out['kinds']} == {'cafe': 1, 'hotel': 1, 'catering': 1}
    assert {i['name']: i['source'] for i in out['items']} == {'Lake View Cafe': 'IndiaRestros', 'Hotel Testpur Residency': 'Overture Maps', 'Testpur Caterers': 'Overture Maps'}
    hotels = client.get('/api/v1/market-data/outlets?city=Testpur&kind=hotel').json()
    assert hotels['total'] == 1 and len(hotels['kinds']) == 3
    assert client.get('/api/v1/market-data/outlets?q=coffee').json()['total'] == 1
    assert [i['name'] for i in client.get('/api/v1/market-data/outlets?q=999001').json()['items']] == ['Testpur Caterers']
    assert client.get('/api/v1/market-data/outlets?q=100%25').json()['total'] == 0
    assert client.get('/api/v1/market-data/outlets?size=500').status_code == 422
    hotel = hotels['items'][0]
    assert (hotel['phone'], hotel['email'], hotel['website']) == ('+91 80 1234 5678, 9876543210', 'stay@residency.in', 'https://residency.example')
    assert client.get('/api/v1/market-data/outlets?city=Testpur&contact=email').json()['total'] == 1
    assert client.get('/api/v1/market-data/outlets?contact=bogus').status_code == 422
    # Re-uploading a file without contact details keeps the ones saved earlier.
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('OVT-L2', 'Hotel Testpur Residency', kind='hotel', city='Testpur')]})
    assert client.get('/api/v1/market-data/outlets?city=Testpur&kind=hotel').json()['items'][0]['phone'] == '+91 80 1234 5678, 9876543210'
    r = client.get('/api/v1/market-data/outlets/export.csv?city=Testpur&contact=any')
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/csv')
    lines = r.text.lstrip('\ufeff').strip().splitlines()
    assert lines[0].startswith('name,kind,star_class,phone,email,website') and len(lines) == 2
    assert lines[1].startswith('Hotel Testpur Residency,hotel,,"+91 80 1234 5678, 9876543210",stay@residency.in,https://residency.example')
    as_user(client, accounts, 'field')
    assert client.get('/api/v1/market-data/outlets').status_code == 403
    assert client.get('/api/v1/market-data/outlets/export.csv').status_code == 403


def test_pincode_areas_load_and_show_in_the_summary(client, accounts, db):
    from app.market_data.load_areas import rows
    collection = {'metadata': {'population_year': 2026}, 'features': [
        {'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [[[77.1, 28.6], [77.2, 28.6], [77.2, 28.7], [77.1, 28.6]]]},
         'properties': {'pincode': '110005', 'offices': ['Karol Bagh SO'], 'district': 'WEST', 'state': 'DELHI', 'population': 123456,
                        'area_km2': 4.2, 'lat': 28.65, 'lon': 77.15, 'neighbours': ['110008']}}]}
    (r,) = rows(collection)
    assert (r['pincode'], r['district'], r['state'], r['population'], r['population_year'], r['neighbours']) == ('110005', 'West', 'Delhi', 123456, 2026, ['110008'])
    db.merge(m.PincodeArea(**{k: v for k, v in r.items() if k != 'updated_at'}))   # the test database may hold real pincode areas
    db.commit()
    as_user(client, accounts)
    areas = client.get('/api/v1/market-data/summary').json()['pincode_areas']
    assert areas['pincodes'] >= 1 and areas['population'] >= 123456 and areas['year'] == 2026


def grid_areas(db, rows=4, cols=5, people=60_000):
    """A grid of square pincode areas, each touching the ones beside it."""
    pin = lambda r, c: f'99{r}{c:03d}'
    for r in range(rows):
        for c in range(cols):
            lat, lon = 20 + r * 0.02, 75 + c * 0.02
            nbs = [pin(rr, cc) for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)) if 0 <= rr < rows and 0 <= cc < cols]
            box = [[lon - .01, lat - .01], [lon + .01, lat - .01], [lon + .01, lat + .01], [lon - .01, lat + .01], [lon - .01, lat - .01]]
            db.add(m.PincodeArea(pincode=pin(r, c), offices=[f'Pytest Office {r}{c} S.O'], district='Pytest', state='Pytest', population=people,
                                 population_year=2025, area_km2=4.0, latitude=lat, longitude=lon, neighbours=nbs,
                                 boundary={'type': 'Polygon', 'coordinates': [box]}))
    db.commit()
    return pin


def connected(pins, neighbours):
    seen, todo = {pins[0]}, [pins[0]]
    while todo:
        for nb in neighbours[todo.pop()]:
            if nb in pins and nb not in seen:
                seen.add(nb)
                todo.append(nb)
    return seen == set(pins)


def test_territories_are_contiguous_lots_and_cities_grow_without_swallowing_each_other(client, accounts, db):
    from app.market_data.territories import generate
    pin = grid_areas(db)
    company = accounts['owner'].company_id
    result = generate(db, company, [('Pytest North', 'PYN', 600_000, pin(0, 0)), ('Pytest South', 'PYS', 600_000, pin(3, 4)),
                                    ('Pytest Nowhere', 'PYX', 1_000_000, '999999')])
    assert result == {'cities': 2, 'territories': 4, 'pincodes': 20, 'cities_without_data': ['Pytest Nowhere']}
    neighbours = {a.pincode: a.neighbours for a in db.scalars(select(m.PincodeArea).where(m.PincodeArea.pincode.like('99%')))}
    as_user(client, accounts)
    seen: list[str] = []
    for city, code in (('Pytest North', 'PYN'), ('Pytest South', 'PYS')):
        items = client.get('/api/v1/market-data/territories', params={'city': city}).json()['items']
        assert [t['code'] for t in items] == [f'{code}-01', f'{code}-02']
        assert sum(t['pincode_count'] for t in items) == 10 and all(t['population'] == 300_000 for t in items)
        assert all(connected(t['pincodes'], neighbours) for t in items)
        assert items[0]['name'].startswith(f'{city} 01 · Pytest Office') and 'S.O' not in items[0]['name']
        seen += [p for t in items for p in t['pincodes']]
    assert len(seen) == len(set(seen)) == 20
    shapes = client.get('/api/v1/market-data/territories/map', params={'city': 'Pytest North'}).json()
    assert len(shapes['features']) == 10 and {f['properties']['territory'] for f in shapes['features']} == {'PYN-01', 'PYN-02'}
    found = client.get('/api/v1/market-data/territories/search', params={'q': pin(0, 0)}).json()['items']
    assert [(h['city'], h['code']) for h in found] == [('Pytest North', 'PYN-01')] and found[0]['match'].startswith(pin(0, 0))
    by_name = client.get('/api/v1/market-data/territories/search', params={'q': 'office 34'}).json()['items']
    assert [h['city'] for h in by_name] == ['Pytest South'] and 'Pytest Office 34' in by_name[0]['match']
    assert {h['code'] for h in client.get('/api/v1/market-data/territories/search', params={'q': 'PYS-0'}).json()['items']} == {'PYS-01', 'PYS-02'}
    assert client.get('/api/v1/market-data/territories/search', params={'q': '50%'}).json()['items'] == []
    north = {t['code']: t['pincodes'] for t in client.get('/api/v1/market-data/territories', params={'city': 'Pytest North'}).json()['items']}
    first = north['PYN-01'][0]
    db.add_all([m.MarketOutlet(company_id=company, source_id=f'TP-{i}', name=f'Pytest Dosa {i}', kind=k, cuisines='south indian', pincode=p, latitude=20, longitude=75)
                for i, (k, p) in enumerate([('restaurant', first), ('restaurant', first), ('cafe', first), ('cafe', pin(3, 4))])])
    db.commit()
    got = client.get('/api/v1/market-data/territories/PYN-01/outlets').json()
    assert got['total'] == 3 and got['kinds'] == [{'kind': 'restaurant', 'count': 2}, {'kind': 'cafe', 'count': 1}]
    assert client.get('/api/v1/market-data/territories/PYN-01/outlets', params={'kind': 'cafe'}).json()['total'] == 1
    assert client.get('/api/v1/market-data/territories/PYN-01/outlets', params={'q': 'dosa 1'}).json()['items'][0]['name'] == 'Pytest Dosa 1'
    assert client.get('/api/v1/market-data/territories/PYN-01/outlets', params={'size': 2}).json()['items'].__len__() == 2
    as_user(client, accounts, 'other')
    assert client.get('/api/v1/market-data/territories/PYN-01/outlets').status_code == 404
    assert client.get('/api/v1/market-data/territories', params={'city': 'Pytest North'}).json()['items'] == []
    assert client.get('/api/v1/market-data/territories/search', params={'q': 'Pytest'}).json()['items'] == []


def test_territory_cities_list_grades_and_only_the_owner_sees_market_data(client, accounts, db):
    as_user(client, accounts, 'field')
    for path in ('summary', 'outlets', 'territories/cities', 'territories?city=Mumbai', 'territories/map?city=Mumbai', 'territories/search?q=Bandra', 'territories/MUM-01/outlets'):
        assert client.get('/api/v1/market-data/' + path).status_code == 403, path
    assert client.post('/api/v1/market-data/territories/generate', json={}).status_code == 403
    assert client.post('/api/v1/market-data/outlets/fill-pincodes', json={}).status_code == 403
    as_user(client, accounts)
    cities = {c['city']: c for c in client.get('/api/v1/market-data/territories/cities').json()['cities']}
    assert (cities['Mumbai']['grade'], cities['Mumbai']['people_per_territory'], cities['Mumbai']['planned']) == ('A', 500_000, 30)
    assert (cities['Pune']['grade'], cities['Pune']['people_per_territory']) == ('B', 400_000)
    assert (cities['Salem']['grade'], cities['Salem']['people_per_territory']) == ('C', 300_000)


def test_places_can_be_viewed_added_edited_and_sorted_and_edits_survive_uploads(client, accounts):
    as_user(client, accounts)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('IRR-E1', 'Zed Bar', city='Sortpur', cost_for_two='900'),
                                                                     row('IRR-E2', 'Alpha Dhaba', city='Sortpur', cost_for_two='200')]})
    names = lambda qs: [i['name'] for i in client.get(f'/api/v1/market-data/outlets?city=Sortpur&{qs}').json()['items']]
    assert names('sort=name') == ['Alpha Dhaba', 'Zed Bar'] and names('sort=cost_for_two&direction=desc') == ['Zed Bar', 'Alpha Dhaba']
    assert client.get('/api/v1/market-data/outlets?sort=password').status_code == 422
    r = client.post('/api/v1/market-data/outlets', json={'name': 'New Cafe', 'kind': 'cafe', 'city': 'Sortpur', 'pincode': '603319',
                                                         'phone': '+91 98765 43210', 'email': 'Owner@NewCafe.in', 'website': 'https://newcafe.in'})
    assert r.status_code == 201, r.text
    new = r.json()
    assert new['source'] == 'Added by hand' and new['email'] == 'owner@newcafe.in' and new['phone'] == '+91 98765 43210' and new['edited']
    assert client.post('/api/v1/market-data/outlets', json={'name': 'Bad', 'city': 'X', 'email': 'not-an-email'}).status_code == 422
    assert client.post('/api/v1/market-data/outlets', json={'name': 'Bad', 'city': 'X', 'website': 'javascript:alert(1)'}).status_code == 422
    zed = next(i for i in client.get('/api/v1/market-data/outlets?city=Sortpur&q=Zed').json()['items'])
    one = client.get(f"/api/v1/market-data/outlets/{zed['id']}").json()
    assert one['source_id'] == 'IRR-E1' and one['menu_items'] == ''
    body = {k: one[k] for k in ('name', 'kind', 'cuisines', 'diet', 'locality', 'city', 'state', 'address', 'latitude', 'longitude', 'hours', 'cost_for_two', 'price_band', 'phone', 'email', 'website')}
    r = client.put(f"/api/v1/market-data/outlets/{zed['id']}", json={**body, 'pincode': one['pincode'] or '', 'name': 'Zed Bar & Kitchen', 'phone': '044 2345 6789'})
    assert r.status_code == 200, r.text
    # Uploading the source file again does not undo the correction.
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('IRR-E1', 'Zed Bar', city='Sortpur')]})
    again = client.get(f"/api/v1/market-data/outlets/{zed['id']}").json()
    assert again['name'] == 'Zed Bar & Kitchen' and again['phone'] == '044 2345 6789'
    as_user(client, accounts, 'other')
    assert client.get(f"/api/v1/market-data/outlets/{zed['id']}").status_code == 404


def test_do_not_contact_list_keeps_blocked_addresses_out_of_mailers_and_calling_lists(client, accounts, db, monkeypatch):
    from app.market_data import contacts
    monkeypatch.setattr(contacts, 'domain_accepts_mail', lambda d: {'good.in': True, 'dead.in': False}.get(d))
    as_user(client, accounts)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [
        row('M-1', 'Mail One', city='Mailpur', email='a@good.in', phone='9876500001'),
        row('M-2', 'Mail Two', city='Mailpur', email='b@good.in', phone='+91 98765 00002'),
        row('M-3', 'Mail Three', city='Mailpur', email='c@dead.in'),
        row('M-4', 'Mail Four', city='Mailpur', email='d@slow.in')]})
    r = client.post('/api/v1/market-data/contact-blocks', json={'values': ['B@Good.in', '098765 00002', 'nonsense'], 'reason': 'unsubscribed'})
    assert r.json() == {'added': 2, 'already_listed': 0, 'invalid': ['nonsense'], 'invalid_count': 1}
    assert client.post('/api/v1/market-data/contact-blocks', json={'values': ['b@good.in'], 'reason': 'manual'}).json()['already_listed'] == 1
    up = client.post('/api/v1/market-data/contact-blocks/import', data={'reason': 'dnd'}, files={'file': ('scrub.csv', b'number,status\n9876500001,DND\n', 'text/csv')})
    assert up.status_code == 200 and up.json()['added'] == 1
    listed = client.get('/api/v1/market-data/contact-blocks').json()
    assert listed['total'] == 3 and listed['counts']['dnd'] == 1 and listed['counts']['unsubscribed'] == 2
    item = next(i for i in client.get('/api/v1/market-data/outlets?city=Mailpur&sort=name').json()['items'] if i['name'] == 'Mail Two')
    assert item['blocked'] == {'b@good.in': 'unsubscribed', '+91 98765 00002': 'unsubscribed'}
    # Email check: the dead domain is marked, the one that did not answer stays unchecked.
    checked = client.post('/api/v1/market-data/outlets/check-emails', json={'city': 'Mailpur'}).json()
    assert (checked['valid'], checked['no_mail_server'], checked['not_answered']) == (2, 1, 1)
    mailer = client.get('/api/v1/market-data/outlets/export.csv?city=Mailpur&purpose=mailer').text.lstrip('﻿').strip().splitlines()
    assert len(mailer) == 3 and mailer[0].endswith('unsubscribe_url')   # a@good.in and d@slow.in; b is unsubscribed, c bounces
    assert not any('b@good.in' in x or 'c@dead.in' in x for x in mailer)
    calling = client.get('/api/v1/market-data/outlets/export.csv?city=Mailpur&purpose=calling').text
    assert '9876500001' not in calling and '98765 00002' not in calling
    # Any mailing list can be checked before it is sent.
    report = client.post('/api/v1/market-data/contact-blocks/check-list', json={'emails': ['a@good.in', 'A@good.in', 'b@good.in', 'c@dead.in', 'x@', 'd@slow.in']}).json()
    assert [i['status'] for i in report['items']] == ['ok', 'duplicate', 'unsubscribed', 'no_mail_server', 'invalid', 'unchecked']
    # The unsubscribe link in a mailer adds the address; a forged link does nothing.
    link = next(x for x in mailer if 'a@good.in' in x).rsplit(',', 1)[1]
    from urllib.parse import parse_qs, urlparse
    qs = {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}
    assert client.post('/api/v1/public/unsubscribe', json={**qs, 't': '0' * 32}).status_code == 404
    client.cookies.clear()
    assert client.post('/api/v1/public/unsubscribe', json=qs).json() == {'unsubscribed': True, 'email': 'a@good.in'}
    as_user(client, accounts)
    assert client.get('/api/v1/market-data/contact-blocks?q=a@good').json()['items'][0]['reason'] == 'unsubscribed'
    gone = client.get('/api/v1/market-data/contact-blocks?reason=dnd').json()['items'][0]
    assert client.delete(f"/api/v1/market-data/contact-blocks/{gone['id']}").json() == {'deleted': True}
    as_user(client, accounts, 'field')
    assert client.get('/api/v1/market-data/contact-blocks').status_code == 403


def test_business_intelligence_is_for_administrators_only(client, accounts, db):
    from app.core.security import password_hasher
    from app.db.models import Role, User
    roles = {r.code: r for r in db.scalars(select(Role).where(Role.company_id.is_(None)))}
    hashed = password_hasher.hash(accounts['password'])
    for key, role in (('admin', 'system_admin'), ('catalog', 'catalog_admin'), ('buyer', 'procurement_manager'), ('auditor', 'auditor')):
        user = User(company_id=accounts['owner'].company_id, email=f'bi-{key}@example.com', full_name=key.title(), password_hash=hashed, roles=[roles[role]])
        db.add(user)
        accounts[key] = user
    db.commit()
    as_user(client, accounts, 'admin')
    for path in ('/api/v1/market-data/summary', '/api/v1/market-data/outlets', '/api/v1/market-data/territories/cities', '/api/v1/supplier-finder/searches'):
        assert client.get(path).status_code == 200, path
    # Post offices are shared by every company, so only the platform owner loads them.
    assert client.post('/api/v1/market-data/post-offices/import', files={'file': ('o.csv', b'x', 'text/csv')}).status_code == 403
    # Product, buying and audit roles no longer reach the AI agents or market data.
    for key in ('catalog', 'buyer', 'auditor'):
        as_user(client, accounts, key)
        for path in ('/api/v1/market-data/summary', '/api/v1/competitor-watch/status', '/api/v1/supplier-finder/searches'):
            assert client.get(path).status_code == 403, (key, path)


def test_deleting_a_place_archives_it_with_history_and_it_can_be_restored(client, accounts, db):
    from sqlalchemy import text
    as_user(client, accounts)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('DEL-1', 'Gone Cafe', city='Delpur'), row('DEL-2', 'Stay Cafe', city='Delpur')]})
    names = lambda qs='': {i['name'] for i in client.get(f'/api/v1/market-data/outlets?city=Delpur{qs}').json()['items']}
    gone = next(i for i in client.get('/api/v1/market-data/outlets?city=Delpur&q=Gone').json()['items'])
    r = client.delete(f"/api/v1/market-data/outlets/{gone['id']}")
    assert r.status_code == 200 and r.json()['is_active'] is False
    assert names() == {'Stay Cafe'} and names('&deleted=true') == {'Gone Cafe'}
    # A later upload of the same file does not bring it back, and the record itself can never be erased.
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('DEL-1', 'Gone Cafe', city='Delpur')]})
    assert names() == {'Stay Cafe'}
    try:
        with db.begin_nested():
            db.execute(text('DELETE FROM market_outlets WHERE id = :i'), {'i': gone['id']})
        raise AssertionError('a place was erased')
    except Exception as e:
        assert 'cannot be deleted' in str(e)
    db.rollback()
    history = db.execute(text("SELECT action, actor_id FROM audit_events WHERE entity_type = 'market_outlets' AND entity_id = :i ORDER BY created_at"), {'i': gone['id']}).all()
    assert [a for a, _ in history] == ['record.deactivated'] and history[0][1] is not None
    assert client.post(f"/api/v1/market-data/outlets/{gone['id']}/restore").json()['is_active'] is True
    assert names() == {'Stay Cafe', 'Gone Cafe'}


def test_every_business_table_keeps_a_change_history(db):
    """New tables get no history automatically: a migration must add the nexa_changes trigger (see 20270109_audit_all_tables)."""
    from sqlalchemy import text
    missing = db.execute(text("""
        SELECT DISTINCT c.table_name FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.column_name = 'company_id'
          AND c.table_name NOT IN ('audit_events', 'roles', 'reclaim_phone_codes', 'bidnet_sign_codes')
          AND EXISTS (SELECT 1 FROM information_schema.columns d WHERE d.table_schema = 'public' AND d.table_name = c.table_name AND d.column_name = 'id')
          AND NOT EXISTS (SELECT 1 FROM information_schema.triggers t WHERE t.event_object_table = c.table_name AND t.trigger_name = 'nexa_changes')""")).scalars().all()
    assert missing == []
