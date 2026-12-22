import time
from sqlalchemy import create_engine, text
env = dict(l.split('=',1) for l in open('../../.env', encoding='utf-8-sig').read().splitlines() if '=' in l and not l.startswith('#'))
eng = create_engine(env['TEST_DATABASE_URL'].strip().strip('\'"'), isolation_level='AUTOCOMMIT')
with eng.connect() as c:
    t = time.time(); c.execute(text('ANALYZE')); print('analyze', round(time.time() - t, 1), 's')
    print(c.execute(text("select relname, n_live_tup from pg_stat_user_tables order by n_live_tup desc limit 5")).all())
