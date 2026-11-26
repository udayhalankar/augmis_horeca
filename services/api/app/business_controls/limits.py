"""PostgreSQL fixed-window limits shared by API workers; no raw tokens stored."""
import hashlib
import time
from sqlalchemy import text
from app.db.session import SessionLocal

def consume(identity,limit,window=60):
    key=hashlib.sha256(identity.encode()).hexdigest();slot=int(time.time())//window
    with SessionLocal() as db:
        count=db.execute(text("INSERT INTO security_rate_buckets(key,slot,count) VALUES(:key,:slot,1) ON CONFLICT(key,slot) DO UPDATE SET count=security_rate_buckets.count+1 RETURNING count"),{'key':key,'slot':slot}).scalar_one()
        db.execute(text('DELETE FROM security_rate_buckets WHERE slot < :slot'),{'slot':slot-2})
        db.commit()
    return count<=limit
