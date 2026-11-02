import uuid
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from app.admin.models import CompanySettings
from app.masters.models import PriceList
from .models import CommercialPolicy


def seed_pricing(db, company_id):
    settings = db.get(CompanySettings, company_id)
    currency = settings.currency if settings else 'INR'
    for code, name, kind in [('STANDARD', 'Standard HORECA', 'standard'), ('WHOLESALE', 'Wholesale', 'wholesale'),
                             ('KEY_ACCOUNT', 'Key account', 'key_account'), ('ECOMMERCE', 'E-commerce', 'ecommerce')]:
        db.execute(insert(PriceList).values(id=uuid.uuid4(), company_id=company_id, code=code, name=name,
            currency=currency, price_type=kind).on_conflict_do_nothing(constraint='uq_price_lists_company_code'))
    lists = {p.code: p for p in db.scalars(select(PriceList).where(PriceList.company_id == company_id))}
    db.execute(insert(CommercialPolicy).values(company_id=company_id, default_price_list_id=lists['STANDARD'].id,
        ecommerce_price_list_id=lists['ECOMMERCE'].id, minimum_margin=0, maximum_salesperson_discount=0,
        approval_threshold=100, quote_validity_days=7, minimum_order=0, version=1).on_conflict_do_nothing())
    db.flush()
