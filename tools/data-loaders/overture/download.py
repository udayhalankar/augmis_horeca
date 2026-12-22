"""Download Overture places for India one file at a time; a file that stalls for 20 minutes is killed and retried."""
import duckdb, os, subprocess, sys, time
REL = 's3://overturemaps-us-west-2/release/2026-12-16.0/theme=places/type=place/'
os.makedirs('parts', exist_ok=True)
con = duckdb.connect(); con.execute("LOAD httpfs; SET s3_region='us-west-2'")
files = [r[0] for r in con.execute(f"select file from glob('{REL}*') order by file").fetchall()]
print('files', len(files), flush=True)
for i, f in enumerate(files):
    if os.path.exists(f'parts/{i:03d}.parquet'): continue
    for attempt in range(5):
        try:
            r = subprocess.run([sys.executable, 'one.py', str(i), f], capture_output=True, text=True, timeout=1200)
            if r.returncode == 0: print('done', i, 'rows', r.stdout.strip().splitlines()[-1], flush=True); break
            print('retry', i, attempt, r.stderr.strip().splitlines()[-1][:150] if r.stderr.strip() else '', flush=True)
        except subprocess.TimeoutExpired:
            print('retry', i, attempt, 'stalled 20 min', flush=True)
        if os.path.exists(f'parts/{i:03d}.parquet.tmp'): os.remove(f'parts/{i:03d}.parquet.tmp')
        time.sleep(15)
    else:
        print('FAILED', i, flush=True)
print('rows', duckdb.connect().execute("select count(*) from 'parts/*.parquet'").fetchone()[0], flush=True)
