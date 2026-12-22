from sqlalchemy import create_engine, text
env = dict(l.split('=',1) for l in open('../../.env', encoding='utf-8-sig').read().splitlines() if '=' in l and not l.startswith('#'))
eng = create_engine(env['TEST_DATABASE_URL'].strip().strip('\'"'))
with eng.connect() as c:
    for r in c.execute(text("select pid, state, now()-xact_start as age, wait_event_type, left(query,120) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")): print(r)
