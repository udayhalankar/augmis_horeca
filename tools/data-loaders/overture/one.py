"""Copy the India part of one Overture places file to parts/NNN.parquet."""
import duckdb, os, sys
i, f = int(sys.argv[1]), sys.argv[2]
out = f'parts/{i:03d}.parquet'
con = duckdb.connect()
con.execute("LOAD httpfs; LOAD spatial; SET s3_region='us-west-2'; SET threads=4; SET http_retries=5; SET http_timeout=60000;")
con.execute(f"""COPY (
  SELECT id, ST_X(geometry) AS lon, ST_Y(geometry) AS lat, confidence, operating_status,
         names."primary" AS name, basic_category, taxonomy."primary" AS category, taxonomy.hierarchy AS hierarchy,
         brand.names."primary" AS brand, phones, websites,
         addresses[1].freeform AS address, addresses[1].locality AS locality, addresses[1].postcode AS postcode,
         addresses[1].region AS region, addresses[1].country AS country
  FROM read_parquet('{f}')
  WHERE bbox.xmin BETWEEN 68.0 AND 97.5 AND bbox.ymin BETWEEN 6.5 AND 35.8
) TO '{out}.tmp' (FORMAT parquet, COMPRESSION zstd)""")
os.replace(out + '.tmp', out)
print(con.execute(f"select count(*) from '{out}'").fetchone()[0])
