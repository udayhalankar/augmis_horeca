from sqlalchemy import select, func, text
from app.db.session import SessionLocal
from app.db.models import Company
from app.masters import models as master
db = SessionLocal()
c = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
P = master.Product
print(db.execute(select(P.catalogue_status, func.count()).where(P.company_id == c.id, P.code.like('HM-%')).group_by(P.catalogue_status)).all())
print('families', db.scalar(select(func.count()).select_from(master.ProductFamily).where(master.ProductFamily.company_id == c.id, master.ProductFamily.code.like('HM-%'))))
refs = db.execute(text("""select tc.table_name, kcu.column_name from information_schema.table_constraints tc
 join information_schema.key_column_usage kcu on tc.constraint_name=kcu.constraint_name
 join information_schema.constraint_column_usage ccu on ccu.constraint_name=tc.constraint_name
 where tc.constraint_type='FOREIGN KEY' and ccu.table_name in (:a,:b)"""), {'a': P.__tablename__, 'b': master.ProductFamily.__tablename__}).all()
ids = select(P.id).where(P.company_id == c.id, P.code.like('HM-%'))
for t, col in refs:
    n = db.execute(text(f'select count(*) from {t} where {col} in (select id from {P.__tablename__} where company_id=:c and code like :p)'), {'c': c.id, 'p': 'HM-%'}).scalar() if t != P.__tablename__ or col != 'family_id' else 0
    if n: print(t, col, n)
