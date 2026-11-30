"""Add the user-approved HORECA category list without replacing existing masters.

Run explicitly for a named company; repeated runs reuse matching categories.
Existing categories and product assignments are never renamed or reparented.
"""
import argparse
import unicodedata

from sqlalchemy import select

from app.core.audit_context import identify
from app.db.models import Company, User
from app.db.session import SessionLocal
from app.migration.unit import Unit
from .models import ProductCategory
from .registry import BY_KEY
from .schemas import CategoryInput
from .service import save

CATEGORIES = (
    ('HC-FURNITURE', 'Furniture & Fixtures'),
    ('HC-KITCHEN', 'Commercial Kitchen Equipment'),
    ('HC-MATERIAL-HANDLING', 'Material Handling Equipment'),
    ('HC-LINENS', 'Soft Furnishings & Linens'),
    ('HC-TABLEWARE', 'Tableware – Cutlery, Plates & Glassware'),
    ('HC-VENTILATION', 'Industrial AC, Fans & Ventilation'),
    ('HC-BARWARE', 'Bar Equipment & Barware'),
    ('HC-BATHROOM', 'Bathroom Fixtures & Accessories'),
    ('HC-ELECTRICAL', 'Electrical Fixtures & Equipment'),
    ('HC-FIRE-SECURITY', 'Security & Fire Equipment'),
    ('HC-ARCHITECTURE', 'Architecture, Interiors & Landscaping'),
    ('HC-POS-AV', 'Point of Sale, AV & Electronics'),
    ('HC-BAKERY', 'Commercial Bakery Equipment'),
    ('HC-OUTDOOR', 'Entertainment & Outdoor'),
    ('HC-DAIRY-MEAT', 'Dairy, Poultry, Fish & Meat Suppliers'),
    ('HC-FRESH-PRODUCE', 'Fresh Vegetables & Fruits Suppliers'),
    ('HC-GRAINS-SPICES', 'Grains, Pulses & Spices Suppliers'),
    ('HC-FLORIST', 'Florist'),
    ('HC-WORKWEAR', 'Uniform & Professional Workwear'),
    ('HC-HOUSEKEEPING', 'Housekeeping & Toiletry Supplies'),
    ('HC-PACKAGING', 'Packaging & Storage Supplies'),
    ('HC-WELLNESS', 'Wellness & Spa Equipment & Suppliers'),
    ('HC-BEVERAGES', 'Beverage & Accessories Suppliers'),
    ('HC-ART-DECOR', 'Art & Decor'),
    ('HC-ECO', 'Eco & Innovative Products'),
)


def normalized(name):
    return ''.join(c for c in unicodedata.normalize('NFKC', name).casefold() if c.isalnum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--company', action='append', required=True, help='Exact company name; repeat to select another company.')
    args = parser.parse_args()
    with SessionLocal() as db:
        for name in dict.fromkeys(args.company):
            company = db.scalar(select(Company).where(Company.name == name, Company.is_active))
            if not company:
                raise ValueError('Active company not found: ' + name)
            actor = next((u for u in db.scalars(select(User).where(User.company_id == company.id, User.is_active).order_by(User.created_at, User.id)) if any(r.code == 'owner' for r in u.roles)), None)
            if not actor:
                raise ValueError('Company has no active owner for audited master creation: ' + name)
            identify(db, actor)
            db.scalar(select(Company.id).where(Company.id == company.id).with_for_update())
            existing = list(db.scalars(select(ProductCategory).where(ProductCategory.company_id == company.id)))
            added = reused = 0
            for code, label in CATEGORIES:
                matches = [r for r in existing if normalized(r.name) == normalized(label)]
                if len(matches) > 1:
                    raise ValueError('Resolve duplicate category names before importing: ' + label)
                if matches:
                    if not matches[0].is_active:
                        raise ValueError('Matching category is inactive; review it before importing: ' + label)
                    reused += 1
                    continue
                if any(r.code == code for r in existing):
                    raise ValueError('Category code already has a different name: ' + code)
                save(Unit(db), BY_KEY['product-categories'], CategoryInput(code=code, name=label), actor, 'user-approved-horeca-categories')
                added += 1
            print(f'{name}: added {added}, reused {reused}; existing categories and assignments preserved.')
        db.commit()


if __name__ == '__main__':
    main()
