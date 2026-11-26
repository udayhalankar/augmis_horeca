from datetime import date
from decimal import Decimal
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.core.security import fail
from app.db.models import Company
from app.masters.models import Product, Customer, PriceList, Uom, ProductCategory
from app.masters.service import audit, check_version, company_record
from . import models as m

REFERENCES = {'product_id': Product, 'customer_id': Customer, 'price_list_id': PriceList,
              'uom_id': Uom, 'category_id': ProductCategory}


def lock_configuration(db, company_id, read=False):
    # Pricing reads share this lock. All master/configuration writers take the
    # exclusive company lock first, so a result cannot mix two configurations.
    db.scalar(select(Company.id).where(Company.id == company_id).with_for_update(read=read))


def uom_factor(product, uom_id):
    if uom_id == product.uom_id:
        return Decimal(1)
    if uom_id == product.sales_uom_id:
        return product.sales_conversion_factor
    if uom_id == product.purchase_uom_id:
        return product.conversion_factor
    fail(422, 'product_uom_mismatch', 'Choose the product’s base, purchase or sales UOM.')


def dated_overlap(left, right):
    return (left.effective_from or date.min) <= (right.get('effective_to') or date.max) and (left.effective_to or date.max) >= (right.get('effective_from') or date.min)


def validate_product_pricing_change(db, product, data, company_id):
    from types import SimpleNamespace
    fields = ('uom_id', 'purchase_uom_id', 'sales_uom_id', 'conversion_factor', 'sales_conversion_factor')
    if all(getattr(product, key) == data[key] for key in fields):
        return
    allowed = {data['uom_id'], data['purchase_uom_id'], data['sales_uom_id']}
    for model in (m.PriceListItem, m.CustomerPrice, m.QuantitySlab):
        if db.scalar(select(model.id).where(model.company_id == company_id, model.product_id == product.id,
            model.is_active, model.uom_id.not_in(allowed)).limit(1)):
            fail(409, 'pricing_uom_in_use', 'Update or deactivate the product’s pricing rules before removing their UOM.')
    changed = SimpleNamespace(**data)
    slabs = list(db.scalars(select(m.QuantitySlab).where(m.QuantitySlab.company_id == company_id,
        m.QuantitySlab.product_id == product.id, m.QuantitySlab.is_active)))
    for index, left in enumerate(slabs):
        for right in slabs[index + 1:]:
            if (left.customer_id, left.price_list_id) != (right.customer_id, right.price_list_id):
                continue
            if not dated_overlap(left, {'effective_from': right.effective_from, 'effective_to': right.effective_to}):
                continue
            lf, rf = uom_factor(changed, left.uom_id), uom_factor(changed, right.uom_id)
            left_hi = left.max_quantity * lf if left.max_quantity is not None else Decimal('Infinity')
            right_hi = right.max_quantity * rf if right.max_quantity is not None else Decimal('Infinity')
            if left.min_quantity * lf <= right_hi and right.min_quantity * rf <= left_hi:
                fail(409, 'slab_conversion_conflict', 'This UOM conversion would make active quantity slabs overlap. Update the slabs first.')


def snapshot(resource, item):
    return {key: getattr(item, key) for key in resource.schema.model_fields}


def record(resource, item, db, company_id):
    values = snapshot(resource, item)
    labels = {}
    for key, model in REFERENCES.items():
        if values.get(key):
            row = db.execute(select(model.code, model.name).where(model.id == values[key], model.company_id == company_id)).first()
            if row:
                labels[key] = f'{row.code} — {row.name}'
    return {'id': item.id, 'values': values, 'labels': labels, 'created_at': item.created_at, 'updated_at': item.updated_at}


def validate(db, resource, data, user, item):
    for key, model in REFERENCES.items():
        if not data.get(key):
            continue
        ref = company_record(db, model, data[key], user.company_id)
        if not ref.is_active and (not item or getattr(item, key, None) != ref.id):
            fail(422, 'inactive_reference', f'{key}: select an active master record.')
    product = company_record(db, Product, data['product_id'], user.company_id) if data.get('product_id') else None
    if product and data.get('uom_id'):
        uom_factor(product, data['uom_id'])
    if not data['is_active'] or resource.key == 'promotions':
        return
    scopes = {'price-items': ['price_list_id', 'product_id', 'uom_id'],
              'customer-prices': ['customer_id', 'product_id', 'uom_id'],
              'category-discounts': ['customer_id', 'category_id'],
              'quantity-slabs': ['product_id', 'customer_id', 'price_list_id']}[resource.key]
    query = select(resource.model).where(resource.model.company_id == user.company_id, resource.model.is_active)
    for key in scopes:
        query = query.where(getattr(resource.model, key) == data.get(key))
    if item:
        query = query.where(resource.model.id != item.id)
    for existing in db.scalars(query):
        if not dated_overlap(existing, data):
            continue
        if resource.key == 'quantity-slabs':
            old_factor = uom_factor(product, existing.uom_id)
            factor = uom_factor(product, data['uom_id'])
            lo = data['min_quantity'] * factor
            hi = data['max_quantity'] * factor if data['max_quantity'] is not None else Decimal('Infinity')
            old_lo = existing.min_quantity * old_factor
            old_hi = existing.max_quantity * old_factor if existing.max_quantity is not None else Decimal('Infinity')
            if hi < old_lo or lo > old_hi:
                continue
        fail(409, 'overlapping_pricing_rule', 'An active rule already covers this scope and date/quantity range. Adjust its dates, quantities or deactivate it first.')


def save_rule(db, resource, payload, user, request_id, record_id=None):
    lock_configuration(db, user.company_id)
    item = company_record(db, resource.model, record_id, user.company_id, lock=True) if record_id else None
    before = snapshot(resource, item) if item else None
    data = payload.model_dump()
    if item:
        check_version(item, data['version'])
        if resource.key in ('price-items','customer-prices'):
            from app.approvals.service import guard_master_change
            guard_master_change(db,item,'price_list_price' if resource.key=='price-items' else 'customer_price',data['unit_price'])
    validate(db, resource, data, user, item)
    if not item:
        item = resource.model(company_id=user.company_id, version=1)
        db.add(item)
    else:
        item.version += 1
    for key, value in data.items():
        if key != 'version':
            setattr(item, key, value)
    db.flush()
    audit(db, user, request_id, f'pricing.{resource.key}.{"updated" if record_id else "created"}',
          resource.key, item.id, before, snapshot(resource, item))
    db.commit()
    return record(resource, item, db, user.company_id)


def policy_values(item):
    from .schemas import PolicyInput
    return {key: getattr(item, key) for key in PolicyInput.model_fields}


def save_policy(db, data, user, request_id):
    lock_configuration(db, user.company_id)
    item = db.get(m.CommercialPolicy, user.company_id, populate_existing=True)
    if not item:
        fail(409, 'pricing_not_configured', 'Initialize company pricing before configuring commercial rules.')
    check_version(item, data.version)
    from app.admin.models import CompanySettings
    company_settings = db.get(CompanySettings, user.company_id)
    for key in ('default_price_list_id', 'ecommerce_price_list_id'):
        if getattr(data, key):
            price_list = company_record(db, PriceList, getattr(data, key), user.company_id)
            if not price_list.is_active or price_list.currency != company_settings.currency:
                fail(422, 'invalid_price_list', 'Default price lists must be active and use the company currency.')
    before = policy_values(item)
    for key, value in data.model_dump(exclude={'version'}).items():
        setattr(item, key, value)
    item.version += 1
    audit(db, user, request_id, 'pricing.policy.updated', 'commercial-policy', user.company_id, before, policy_values(item))
    db.commit()
    return policy_values(item)
