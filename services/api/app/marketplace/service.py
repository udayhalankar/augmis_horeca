"""Customer-created reverse auctions (marketplace) — phase 1: requirement, ₹ fee and publication.

The customer describes a catalogue product or a custom requirement, pays the platform fee and the auction is
published to the company's public auction board. Suppliers of the mapped categories are notified.
Bidding with deposits and award are phase 2. Payments use the built-in simulator until Razorpay is configured.
"""
import hashlib
import re
import uuid
from datetime import timedelta
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, company_record
from app.sales import common as c
from app.auto_sourcing import service as auto
from . import models as m

CENT = D('0.01')
DURATIONS = (20, 30, 60, 120, 240, 1440)   # auction length choices, minutes
DIMENSION_UNITS = ('mm', 'cm', 'm', 'in')
FILE_TYPES = {'.png': ('image/png', b'\x89PNG\r\n\x1a\n'), '.jpg': ('image/jpeg', b'\xff\xd8\xff'), '.jpeg': ('image/jpeg', b'\xff\xd8\xff'),
    '.webp': ('image/webp', b'RIFF'), '.pdf': ('application/pdf', b'%PDF-')}


# ----------------------------------------------------------------- configuration

def config(db, company_id):
    """The approved auto-sourcing policy carries the marketplace switch, fees and the category → supplier mapping."""
    policy = auto.policy_for(db, company_id)
    settings = auto.settings_of(policy) if policy else auto.DEFAULTS
    active = bool(policy and policy.status == 'approved' and policy.enabled and settings.get('marketplace_enabled'))
    return policy, settings, active


def _require(db, company_id):
    policy, settings, active = config(db, company_id)
    if not active: fail(409, 'marketplace_unavailable', 'Customer auctions are not open on this storefront yet. Contact your account team.')
    return policy, settings


def gst_part(amount):
    """GST inside a GST-inclusive amount at 18%."""
    return (D(amount) * 18 / 118).quantize(CENT, rounding=ROUND_HALF_UP)


def _categories(db, policy):
    """Active categories a customer may choose: every mapped category and everything below it."""
    rows = list(db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == policy.company_id, master.ProductCategory.is_active)))
    children = {}
    for row in rows: children.setdefault(row.parent_id, []).append(row)
    roots = {str(r['product_category_id']) for r in auto.settings_of(policy)['categories']}
    allowed, stack = {}, [r for r in rows if str(r.id) in roots]
    while stack:
        row = stack.pop()
        if str(row.id) in allowed: continue
        allowed[str(row.id)] = row; stack.extend(children.get(row.id, []))
    return allowed


def _path(db, category, allowed):
    names, row = [], category
    while row is not None and str(row.id) in allowed:
        names.insert(0, row.name); row = db.get(master.ProductCategory, row.parent_id) if row.parent_id else None
    return names


def _subtree(allowed, category_id):
    ids, frontier = {str(category_id)}, [str(category_id)]
    while frontier:
        parent = frontier.pop()
        for row in allowed.values():
            if str(row.parent_id) == parent and str(row.id) not in ids: ids.add(str(row.id)); frontier.append(str(row.id))
    return ids


def options(db, user):
    from app.commerce import service as shop
    _, customer, _ = shop.identity(db, user)
    policy, settings, active = config(db, user.company_id)
    allowed = _categories(db, policy) if active else {}
    addresses = [{'id': 'billing', 'label': 'Billing address', 'address': customer.billing_address}] + [
        {'id': str(a.id), 'label': a.label, 'address': a.address} for a in customer.delivery_addresses if getattr(a, 'is_active', True)]
    uoms = db.scalars(select(master.Uom).where(master.Uom.company_id == user.company_id, master.Uom.is_active).order_by(master.Uom.code))
    return c.encode({'enabled': active,
        'fee': settings['marketplace_fee'], 'fee_gst': gst_part(settings['marketplace_fee']), 'deposit_percent': settings['marketplace_deposit_percent'],
        'award_days': settings['marketplace_award_days'], 'gateway_fee_percent': settings['marketplace_gateway_fee_percent'],
        'min_budget': settings['marketplace_min_budget'], 'step_percent': settings['step_percent'], 'floor_percent': settings['floor_percent'],
        'start_delay_minutes': settings['start_delay_minutes'], 'durations': DURATIONS, 'dimension_units': DIMENSION_UNITS,
        'payment_provider': provider(),
        'categories': [{'id': r.id, 'name': r.name, 'parent_id': r.parent_id if r.parent_id and str(r.parent_id) in allowed else None} for r in sorted(allowed.values(), key=lambda r: r.name)],
        'addresses': addresses, 'uoms': [{'id': u.id, 'code': u.code, 'name': u.name} for u in uoms]})


def products(db, user, category_id):
    policy, _ = _require(db, user.company_id)
    allowed = _categories(db, policy)
    if str(category_id) not in allowed: fail(404, 'marketplace_category', 'Choose one of the listed categories.')
    ids = [uuid.UUID(i) for i in _subtree(allowed, category_id)]
    rows = db.scalars(select(master.Product).where(master.Product.company_id == user.company_id, master.Product.is_active, master.Product.publish_to_ecommerce,
        master.Product.in_catalogue, (master.Product.category_id.in_(ids)) | (master.Product.subcategory_id.in_(ids))).order_by(master.Product.name).limit(200))
    out = []
    for p in rows:
        uom = db.get(master.Uom, p.sales_uom_id)
        out.append({'id': p.id, 'code': p.code, 'name': p.name, 'description': p.description, 'uom_id': p.sales_uom_id, 'uom': uom.code if uom else '',
            'list_price': p.standard_selling_price})
    return c.encode({'items': out})


def provider():
    return 'razorpay' if getattr(get_settings(), 'razorpay_key_id', '') else 'simulator'


# ----------------------------------------------------------------- requests

def _text(value, limit, label, minimum=0):
    value = (value or '').strip()
    if len(value) < minimum: fail(422, 'marketplace_text', f'{label} needs at least {minimum} characters.')
    return value[:limit]


def create(db, user, data):
    from app.commerce import service as shop
    _, customer, _ = shop.identity(db, user, ordering=True)
    policy, settings = _require(db, user.company_id)
    allowed = _categories(db, policy)
    category = allowed.get(str(data.category_id))
    if not category: fail(422, 'marketplace_category', 'Choose one of the listed categories.')
    if any(str(r.parent_id) == str(category.id) for r in allowed.values()) and not data.allow_parent:
        fail(422, 'marketplace_category_depth', 'Choose the most specific category available (sub-category, type and sub-type).')
    item, product = {}, None
    if data.product_id:
        product = company_record(db, master.Product, data.product_id, user.company_id)
        in_tree = {str(product.category_id), str(product.subcategory_id)} & _subtree(allowed, category.id)
        if not (product.is_active and product.publish_to_ecommerce and in_tree): fail(422, 'marketplace_product', 'Choose a catalogue product from the selected category.')
        uom_id = product.sales_uom_id
        item = {'kind': 'catalogue', 'name': product.name, 'code': product.code, 'specifications': _text(data.specifications, 4000, 'Notes') or product.description or product.name}
    else:
        if not data.custom: fail(422, 'marketplace_item', 'Choose a catalogue product or describe a custom product.')
        x = data.custom
        dims = {k: str(getattr(x, k)) for k in ('length', 'width', 'height') if getattr(x, k) is not None}
        if dims and x.dimension_unit not in DIMENSION_UNITS: fail(422, 'marketplace_dimensions', 'Choose the unit for the dimensions.')
        uom_id = company_record(db, master.Uom, data.uom_id, user.company_id).id if data.uom_id else fail(422, 'marketplace_uom', 'Choose the unit of quantity.')
        item = {'kind': 'custom', 'name': _text(x.name, 200, 'Product name', 3), 'dimensions': {**dims, 'unit': x.dimension_unit} if dims else {},
            'weight': x.weight or '', 'material': _text(x.material, 200, 'Material'), 'colour': _text(x.colour, 100, 'Colour'), 'finish': _text(x.finish, 200, 'Finish'),
            'specifications': _text(x.specifications, 4000, 'Specifications', 20)}
    address = next((a for a in options_addresses(customer) if a['id'] == (data.address_id or 'billing')), None)
    if not address or not address['address']: fail(422, 'marketplace_address', 'Choose a delivery address with a city.')
    area = ', '.join(v for v in [(address['address'] or {}).get('city'), (address['address'] or {}).get('state')] if v)
    now = utcnow()
    if data.duration_minutes not in DURATIONS: fail(422, 'marketplace_duration', 'Choose one of the auction lengths offered.')
    earliest = now + timedelta(minutes=int(settings['start_delay_minutes']))
    opens_at = max(data.opens_at or earliest, earliest)
    closes_at = opens_at + timedelta(minutes=data.duration_minutes)
    if data.required_on <= closes_at.date(): fail(422, 'marketplace_required_on', 'The required-by date must be after the auction closes.')
    budget = D(data.budget).quantize(CENT)
    if budget < D(str(settings['marketplace_min_budget'])): fail(422, 'marketplace_budget', f"The starting price must be at least ₹{settings['marketplace_min_budget']}.")
    step = D(data.step_percent if data.step_percent is not None else settings['step_percent'])
    floor = D(data.floor_percent if data.floor_percent is not None else settings['floor_percent'])
    if not D('0.5') <= step <= 20: fail(422, 'marketplace_step', 'The bid step must be between 0.5% and 20% of the starting price.')
    if not 10 <= floor <= 95: fail(422, 'marketplace_floor', 'The floor must be between 10% and 95% of the starting price.')
    row = m.Request(company_id=user.company_id, code=allocate_number(db, user.company_id, 'MARKETPLACE_REQUEST', 'CA'), customer_id=customer.id, user_id=user.id,
        status='awaiting_fee', category_id=category.id, category_path=_path(db, category, allowed), product_id=product.id if product else None, item=c.encode(item),
        quantity=D(data.quantity), uom_id=uom_id, delivery_address=c.encode(address['address']), delivery_area=area or 'India', required_on=data.required_on,
        budget=budget, step_percent=step, floor_percent=floor, opens_at=opens_at, closes_at=closes_at, detail={'duration_minutes': data.duration_minutes})
    db.add(row); db.flush()
    fee = D(str(settings['marketplace_fee']))
    if fee > 0:
        db.add(m.Payment(company_id=user.company_id, request_id=row.id, kind='customer_fee', payer_id=user.id, amount=fee, gst_included=gst_part(fee),
            status='created', provider=provider(), detail={})); db.flush()
    else:
        _publish(db, policy, row, now)
    return output(db, row, user)


def options_addresses(customer):
    return [{'id': 'billing', 'address': customer.billing_address}] + [{'id': str(a.id), 'address': a.address} for a in customer.delivery_addresses]


def own(db, user, ident):
    from app.commerce import service as shop
    _, customer, _ = shop.identity(db, user)
    row = company_record(db, m.Request, ident, user.company_id)
    if row.customer_id != customer.id: fail(404, 'marketplace_request', 'This auction belongs to another account.')
    return row


def fee_payment(db, row):
    return db.scalar(select(m.Payment).where(m.Payment.request_id == row.id, m.Payment.kind == 'customer_fee').order_by(m.Payment.created_at.desc()))


def pay_fee(db, user, ident, data):
    """Simulator: records the customer fee as paid and publishes. Razorpay (phase 3) confirms through its signed callback instead."""
    row = own(db, user, ident)
    check_version(row, data.version)
    if row.status != 'awaiting_fee': fail(409, 'marketplace_fee_state', 'The fee for this auction is already settled.')
    payment = fee_payment(db, row)
    if not payment or payment.status != 'created': fail(409, 'marketplace_fee_state', 'No fee is awaiting payment.')
    if payment.provider != 'simulator': fail(409, 'marketplace_gateway', 'Complete the payment in the payment window.')
    policy, _ = _require(db, user.company_id)
    now = utcnow()
    payment.status = 'paid'; payment.paid_at = now; payment.provider_payment_id = f'SIM-{uuid.uuid4().hex[:14].upper()}'; payment.version += 1
    _publish(db, policy, row, now)
    return output(db, row, user)


def _publish(db, policy, row, now):
    settings = auto.settings_of(policy)
    earliest = now + timedelta(minutes=int(settings['start_delay_minutes']))
    if row.opens_at < earliest:   # paid after the chosen opening: keep the chosen length, open at the earliest slot
        length = row.closes_at - row.opens_at; row.opens_at = earliest; row.closes_at = earliest + length
    row.status = 'published'; row.published_at = now; row.version += 1
    db.flush()
    _notify_suppliers(db, policy, row)


def _notify_suppliers(db, policy, row):
    from app.work.service import notice
    from app.db.models import User
    entries = auto.suppliers_for_category(db, policy, row.category_id, [(row.delivery_address or {}).get(k, '') for k in ('city', 'state')])
    for entry in entries:
        for contact in entry['contacts']:
            opens = row.opens_at.astimezone(ZoneInfo('Asia/Kolkata'))
            notice(db, row.company_id, contact, f'marketplace:{row.id}:published:{contact.id}', f'{row.code}: Customer auction invitation',
                f"A customer needs {format(D(row.quantity).normalize(), 'f')} × {row.item.get('name')} delivered to {row.delivery_area}. Bidding opens "
                f"{opens.day} {opens.strftime('%b %Y, %H:%M')} (Asia/Kolkata) at a starting price of ₹{row.budget}.", path='/supplier/auctions', permission='srm.portal', external=True)
    row.detail = c.encode({**(row.detail or {}), 'notified_suppliers': len(entries)}); db.flush()
    return len(entries)


def cancel(db, user, ident, data):
    row = own(db, user, ident)
    if row.status != 'awaiting_fee': fail(409, 'marketplace_cancel', 'A published auction cannot be cancelled here. Contact your account team.')
    row.status = 'cancelled'; row.version += 1
    payment = fee_payment(db, row)
    if payment and payment.status == 'created': payment.status = 'cancelled'; payment.version += 1
    db.flush()
    return output(db, row, user)


def phase(row, now=None):
    if row.status != 'published': return row.status
    now = now or utcnow()
    return 'upcoming' if now < row.opens_at else 'live' if now < row.closes_at else 'closed'


def ladder(row):
    start = D(row.budget)
    step = auto.lot_step(start, row.step_percent)
    return {'starting_price': start, 'step': step, 'next_bid_at_most': (start - step).quantize(CENT), 'floor': auto.lot_floor(start, row.floor_percent)}


def output(db, row, user=None):
    uom = db.get(master.Uom, row.uom_id)
    fee = fee_payment(db, row)
    files = list(db.scalars(select(m.File).where(m.File.request_id == row.id).order_by(m.File.created_at)))
    return c.encode({'id': row.id, 'code': row.code, 'status': row.status, 'phase': phase(row), 'version': row.version,
        'category_path': row.category_path, 'category_id': row.category_id, 'product_id': row.product_id, 'item': row.item,
        'quantity': row.quantity, 'uom': uom.code if uom else '', 'delivery_area': row.delivery_area, 'delivery_address': row.delivery_address,
        'required_on': row.required_on, 'opens_at': row.opens_at, 'closes_at': row.closes_at, 'published_at': row.published_at,
        'step_percent': row.step_percent, 'floor_percent': row.floor_percent, **ladder(row),
        'notified_suppliers': (row.detail or {}).get('notified_suppliers'), 'created_at': row.created_at,
        'fee': {'amount': fee.amount, 'gst_included': fee.gst_included, 'status': fee.status, 'provider': fee.provider, 'reference': fee.provider_payment_id, 'paid_at': fee.paid_at} if fee else None,
        'files': [{'id': f.id, 'filename': f.filename, 'size_bytes': f.size_bytes} for f in files]})


def mine(db, user, page=1):
    from app.commerce import service as shop
    _, customer, _ = shop.identity(db, user)
    rows = db.scalars(select(m.Request).where(m.Request.company_id == user.company_id, m.Request.customer_id == customer.id)
        .order_by(m.Request.created_at.desc()).offset((page - 1) * 25).limit(25))
    return {'items': [output(db, r, user) for r in rows], 'page': page}


def staff_list(db, user, page=1):
    rows = db.scalars(select(m.Request).where(m.Request.company_id == user.company_id).order_by(m.Request.created_at.desc()).offset((page - 1) * 25).limit(25))
    out = []
    for r in rows:
        customer = db.get(master.Customer, r.customer_id)
        out.append({**output(db, r, user), 'customer': customer.name if customer else ''})
    return {'items': out, 'page': page}


# ----------------------------------------------------------------- attachments

def attach(db, user, ident, filename, data):
    row = own(db, user, ident)
    if row.status != 'awaiting_fee': fail(409, 'marketplace_locked', 'Attachments can be added before the fee is paid.')
    if not data or len(data) > 10 * 1024 * 1024: fail(413, 'file_size', 'Choose a nonempty image or PDF up to 10 MB.')
    filename = re.sub(r'[^\w .()-]', '_', Path(filename or 'attachment').name)[:200]; ext = Path(filename).suffix.lower()
    kind = FILE_TYPES.get(ext)
    if not kind or not data.startswith(kind[1]) or (ext == '.webp' and data[8:12] != b'WEBP'): fail(415, 'file_type', 'Use a valid PNG, JPEG, WEBP or PDF.')
    digest = hashlib.sha256(data).hexdigest()
    if db.scalar(select(m.File.id).where(m.File.request_id == row.id, m.File.sha256 == digest)): return output(db, row, user)
    if len(list(db.scalars(select(m.File.id).where(m.File.request_id == row.id)))) >= 5: fail(422, 'attachment_limit', 'Up to five drawings or photos per auction.')
    storage = get_settings().upload_dir; storage.mkdir(parents=True, exist_ok=True); key = uuid.uuid4().hex; target = storage / key; target.write_bytes(data)
    try:
        db.add(m.File(company_id=user.company_id, request_id=row.id, filename=filename, content_type=kind[0], size_bytes=len(data), storage_key=key, sha256=digest))
        row.version += 1; db.flush()
    except Exception:
        target.unlink(missing_ok=True); raise
    return output(db, row, user)


def file_for(db, user, ident, file_id):
    row = own(db, user, ident)
    item = company_record(db, m.File, file_id, user.company_id)
    if item.request_id != row.id: fail(404, 'file_unavailable', 'This file belongs to another auction.')
    return item


# ----------------------------------------------------------------- public board

def board_items(db, company_id, now=None):
    """Published customer auctions in the same shape as the auto-sourced listings. Never the customer's identity."""
    now = now or utcnow()
    rows = db.scalars(select(m.Request).where(m.Request.company_id == company_id, m.Request.status == 'published',
        m.Request.closes_at >= now - timedelta(days=7)).order_by(m.Request.opens_at.desc()).limit(60))
    items = []
    for r in rows:
        uom = db.get(master.Uom, r.uom_id); l = ladder(r); it = r.item or {}
        detail = [it.get('specifications', '')]
        dims = it.get('dimensions') or {}
        if dims: detail.insert(0, ' × '.join(dims[k] for k in ('length', 'width', 'height') if k in dims) + f" {dims.get('unit', '')}")
        if it.get('material'): detail.append(f"Material: {it['material']}")
        items.append(c.encode({'code': r.code, 'title': it.get('name', ''), 'status': 'scheduled' if phase(r, now) == 'upcoming' else phase(r, now), 'phase': phase(r, now),
            'opens_at': r.opens_at, 'closes_at': r.closes_at, 'timezone': 'Asia/Kolkata', 'required_on': r.required_on, 'payment_term': 'Agreed with the buyer',
            'delivery_area': r.delivery_area, 'category': r.category_path[-1] if r.category_path else 'Customer requirement', 'bids': 0, 'revision': 1,
            'source': 'customer', 'category_path': r.category_path,
            'lots': [{'name': it.get('name', ''), 'specifications': ' · '.join(x for x in detail if x)[:600], 'starting_price': str(l['starting_price']), 'current_lowest': None,
                'next_bid_at_most': str(l['next_bid_at_most']), 'floor': str(l['floor']), 'step': str(l['step']),
                'items': [{'product': it.get('name', ''), 'quantity': str(r.quantity), 'uom': uom.code if uom else ''}]}]}))
    return items
