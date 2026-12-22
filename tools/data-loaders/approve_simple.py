"""Approve every active draft simple product (no variants) in the demo company, as the owner asked on 2026-12-21.
Approved only, not published: they have no prices or photos yet, so the storefront would show them empty."""
import uuid
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import Company, User
from app.masters import models as master
from app.services.access import permission_codes
from app.commerce.approvals import Decision, Pick, decide
from app.commerce.catalog import configurable_families

db = SessionLocal()
c = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
owner = next(u for u in db.scalars(select(User).where(User.company_id == c.id, User.is_active.is_(True))) if 'platform.owner.manage' in permission_codes(u))
families = configurable_families(db, c.id)
P = master.Product
simple = [r.id for r in db.scalars(select(P).where(P.company_id == c.id, P.catalogue_status == 'draft', P.is_active.is_(True)))
          if r.family_id not in families]
done = 0
for i in range(0, len(simple), 200):
    out = decide(db, owner, str(uuid.uuid4()), Decision(action='approve', items=[Pick(kind='simple', id=x) for x in simple[i:i + 200]], publish=False))
    done += out['listings']
print('simple drafts', len(simple), 'approved', done)
