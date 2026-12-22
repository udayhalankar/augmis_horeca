"""Queue supplier-finder searches (manufacturers, stockists, resellers) for one area in the demo company. Usage: queue_searches.py "Mumbai, Maharashtra" """
import sys
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import Company, User
from app.services.access import permission_codes
from app.supplier_finder import facts, models as m

GROUPS = [
    ['disposable food containers', 'aluminium foil containers', 'bagasse plates and bowls', 'paper cups', 'wooden cutlery', 'paper bags', 'cling film', 'garbage bags'],
    ['commercial kitchen equipment', 'commercial refrigeration', 'commercial ovens', 'commercial dishwashers', 'stainless steel kitchen fabrication', 'coffee machines'],
    ['hotel crockery', 'glassware', 'stainless steel cutlery', 'commercial cookware', 'bakeware', 'buffet and chafing dishes'],
    ['hotel guest amenities', 'hotel toiletries', 'hotel bed linen', 'hotel towels', 'bathrobes', 'guest slippers'],
    ['housekeeping cleaning chemicals', 'housekeeping equipment', 'tissue paper and napkins', 'washroom dispensers', 'hand dryers', 'mops and janitorial supplies'],
    ['restaurant furniture', 'hotel room furniture', 'banquet furniture', 'outdoor furniture'],
]
area = sys.argv[1] if len(sys.argv) > 1 else 'Mumbai, Maharashtra'
db = SessionLocal()
c = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
owner = next(u for u in db.scalars(select(User).where(User.company_id == c.id, User.is_active.is_(True))) if 'platform.owner.manage' in permission_codes(u))
for cats in GROUPS:
    db.add(m.Search(company_id=c.id, created_by=owner.id, categories=cats, area=area, state_code=facts.state_for_area(area) or '',
                    keywords='manufacturers, stockists, distributors and B2B resellers with a published phone or e-mail', max_leads=50, status='queued'))
db.commit()
print('queued', len(GROUPS), 'searches for', area)
