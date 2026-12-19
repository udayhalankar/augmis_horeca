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
               row('D1', pincode='', address='Wrong pin 999999 here', lat='13.5', lon='80.5')]                 # not a real pincode
    client.post('/api/v1/market-data/outlets/batch', json={'rows': near + targets})
    r = client.post('/api/v1/market-data/outlets/fill-pincodes')
    assert r.status_code == 200, r.text
    assert r.json() == {'from_address': 1, 'from_nearby': 1, 'left_empty': 2}
    db.expire_all()
    got = {o.source_id: (o.pincode, o.pincode_source, o.pincode_confidence) for o in db.scalars(select(m.MarketOutlet).where(m.MarketOutlet.source_id.in_(['A1', 'B1', 'C1', 'N0'])))}
    assert got['A1'] == ('603319', 'address', None) and got['B1'] == ('603301', 'nearby', 100)
    assert got['C1'] == (None, '', None) and got['N0'] == ('603301', 'file', None)
    client.post('/api/v1/market-data/outlets/batch', json={'rows': [row('B1', pincode='', lat='12.4302', lon='79.8302')]})
    db.expire_all()
    assert db.scalar(select(m.MarketOutlet).where(m.MarketOutlet.source_id == 'B1')).pincode == '603301'
    city = client.get('/api/v1/market-data/summary').json()['outlets'][0]
    assert (city['from_address'], city['from_nearby']) == (1, 1)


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
