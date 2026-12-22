"""Turn Overture places (parts/*.parquet) into a market-outlet CSV for the cities indiarestros does not cover.

Keeps eateries, cafés, bakeries, sweet shops, bars, caterers and hotels; drops closed and low-confidence places;
assigns pincode and city from our pincode boundaries; drops places already in market data (same name within 50 m);
merges Overture's own duplicates (same name within 50 m, keeping the highest confidence)."""
import duckdb, json

COVERED = ('Delhi', 'Mumbai', 'Bengaluru', 'Hyderabad', 'Ahmedabad', 'Surat', 'Chennai', 'Kolkata', 'Pune', 'Jaipur', 'Lucknow',
           'Indore', 'Nagpur', 'Pimpri-Chinchwad', 'Thane', 'Ghaziabad', 'Vadodara', 'Coimbatore', 'Gurgaon')
con = duckdb.connect('work.duckdb')
con.execute('INSTALL spatial; LOAD spatial;')

con.execute("""create or replace table pins as
  select pincode, city, state, district, ST_GeomFromGeoJSON(boundary) g from read_json_auto('city_pincodes.ndjson')""")

con.execute("""create or replace table places as
select id, lon, lat, confidence, name, brand, address, locality, category, basic_category b,
  case
    when basic_category in ('hotel','resort','lodging','private_lodging') then 'hotel'
    when category = 'caterer' then 'catering'
    when category in ('bakery','patisserie_cake_shop') then 'bakery'
    when category in ('ice_cream_shop','dessert_shop','candy_store','chocolatier') or category like '%sweet%' then 'sweets'
    when basic_category = 'bar' then 'bar'
    when basic_category in ('cafe','coffee_shop','non_alcoholic_beverage_venue','smoothie_juice_bar') then 'cafe'
    when basic_category in ('fast_food_restaurant','food_truck_stand') or category in ('diner','sandwich_shop','burger_restaurant','pizza_restaurant') then 'fast-food'
    when category in ('food_court') then 'food-court'
    else 'restaurant' end as kind,
  case when category like '%_restaurant' and category not in ('fast_food_restaurant','theme_restaurant','bar_and_grill_restaurant','breakfast_and_brunch_restaurant')
       then replace(replace(category, '_restaurant', ''), '_', '-') else '' end as cuisine
from read_parquet('parts/*.parquet')
where (country = 'IN' or country is null)
  and coalesce(operating_status, 'open') <> 'permanently_closed'
  and confidence >= 0.4 and name is not null and length(trim(name)) > 1
  and category is distinct from 'internet_cafe'
  and (basic_category in ('restaurant','fast_food_restaurant','casual_eatery','cafe','coffee_shop','non_alcoholic_beverage_venue',
                          'smoothie_juice_bar','bar','food_truck_stand','hotel','resort','lodging','private_lodging')
       or category in ('caterer','patisserie_cake_shop','food_court'))""")
print('food and hotel places in India', con.execute('select count(*) from places').fetchone()[0])

con.execute("""create or replace table located as
select p.*, k.pincode, k.city, k.state from places p join pins k on ST_Contains(k.g, ST_Point(p.lon, p.lat))""")
# indiarestros already lists eateries in these cities, but not hotels or caterers: keep those everywhere
con.execute(f"delete from located where city in {COVERED} and kind not in ('hotel', 'catering')")
print('inside the other cities', con.execute('select count(*) from located').fetchone()[0])

# a name key: lower case, letters and digits only
con.execute("create or replace macro nk(s) as regexp_replace(lower(s), '[^a-z0-9]', '', 'g')")
con.execute("create or replace table existing as select nk(name) k, lat, lon from read_csv_auto('existing_outlets.csv') where lat is not null")
before = con.execute('select count(*) from located').fetchone()[0]
con.execute("""delete from located l where exists (select 1 from existing e
  where e.lat between l.lat - 0.0005 and l.lat + 0.0005 and e.lon between l.lon - 0.0005 and l.lon + 0.0005 and e.k = nk(l.name))""")
print('already in market data', before - con.execute('select count(*) from located').fetchone()[0])

# Overture's own duplicates: same name key within ~50 m; keep the most confident
before = con.execute('select count(*) from located').fetchone()[0]
con.execute("""create or replace table final as
with keyed as (select *, nk(name) k, round(lat / 0.0005) gy, round(lon / 0.0005) gx from located),
ranked as (select *, row_number() over (partition by k, gy, gx order by confidence desc, length(coalesce(address, '')) desc, id) r from keyed)
select * exclude (r, gy, gx) from ranked where r = 1""")
print('merged Overture duplicates', before - con.execute('select count(*) from final').fetchone()[0])

con.execute("""copy (select 'OVT-' || left(id, 36) as id, name, kind, cuisine as cuisines, '' as diet, coalesce(locality, '') as locality,
  city, state, pincode, coalesce(address, '') as address, round(lat, 6) as lat, round(lon, 6) as lon,
  '' as hours, null as cost_for_two, null as price_band, '' as menu_items, '' as url
  from final order by city, pincode, name) to 'overture_outlets.csv' (header, delimiter ',')""")
rows = con.execute(f"""select city, city in {COVERED} covered, count(*) n, count(*) filter (where kind = 'hotel') hotels,
  count(*) filter (where kind = 'catering') caterers from final group by 1, 2 order by 3 desc""").fetchall()
json.dump(rows, open('overture_city_counts.json', 'w'))
print('total', sum(r[2] for r in rows), 'cities', len(rows))
for r in rows: print(r)
