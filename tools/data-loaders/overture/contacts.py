"""Phones, emails and websites from the raw Overture files for the places already loaded (overture_outlets.csv)."""
import duckdb
con = duckdb.connect()
con.execute("create table ids as select substr(id, 5) id from read_csv_auto('overture_outlets.csv', all_varchar=true)")
con.execute("""copy (select r.id, array_to_string(r.phones, ' | ') phones, array_to_string(r.emails, ' | ') emails, r.websites[1] website
  from read_parquet('raw/*.parquet') r join ids using (id)
  where r.bbox.xmin between 68.0 and 97.5 and r.bbox.ymin between 6.5 and 35.8
    and (len(r.phones) > 0 or len(r.emails) > 0 or len(r.websites) > 0)) to 'overture_contacts.csv' (header)""")
print(con.execute("""select count(*), count(*) filter (where phones <> ''), count(*) filter (where emails <> ''), count(*) filter (where website <> '')
  from read_csv_auto('overture_contacts.csv', all_varchar=true)""").fetchone())
