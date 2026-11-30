"""Storefront shortfalls → policy-approved requisition → reverse auction → qualified suppliers.

Existing services do the work (requisition, procurement review, auction save/submit/review/
publish, invitations and qualification). An approved policy names a buyer who prepares
documents and an independent manager whose standing approval is recorded on each
requisition and auction. Nothing runs unless the company policy is approved and enabled.
"""
import logging
import uuid
from datetime import timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from types import SimpleNamespace
from sqlalchemy import select, func
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import company_record
from app.sales import common as c, models as sales
from app.procurement import models as procurement
from . import models as m

logger = logging.getLogger('nexahoreca.auto_sourcing')
CENT = D('0.01')
DEFAULTS = {
    'start_percent': 70,            # auction starting price = 70% of the customer's (discounted) price
    'step_percent': 3,              # every bid ≥ 3% of the lot starting price below the current lowest bid
    'floor_percent': 50,            # no bid below 50% of the lot starting price
    'start_delay_minutes': 10,      # bidding opens 10 minutes after publication
    'duration_minutes': 20,
    'reschedule_delay_minutes': 60, # next slot after a round without valid bids
    'max_reschedules': 3,
    'local_head_start_minutes': 5,  # local suppliers are invited this much earlier
    'delivery_days': 3,             # required delivery after the auction closes
    'minimum_suppliers': 2,
    'min_auction_value': None,      # INR starting value; smaller batches keep collecting demand
    'min_item_value': None,         # INR starting value per item; smaller items wait for more demand
    'max_auction_value': None,      # INR; larger batches go to the buyer instead
    'max_daily_value': None,        # INR across all batches launched today
    'payment_term_id': None,
    'categories': [],               # [{'product_category_id', 'supplier_category_ids': [...]}]
    # Customer-created auctions (marketplace)
    'marketplace_enabled': False,
    'marketplace_fee': 2000,                 # INR incl. GST, paid by the customer on submission, non-refundable
    'marketplace_deposit_percent': 2,        # % of the starting price, paid by each supplier before bidding
    'marketplace_award_days': 7,             # deposits are refunded if the customer has not awarded within this many days
    'marketplace_gateway_fee_percent': 2.36, # payment-gateway charge (incl. GST) deducted from refunded deposits
    'marketplace_min_budget': 1000,          # smallest starting price a customer may set
}


# ----------------------------------------------------------------- pricing (pure, unit-tested)

def customer_base_price(line):
    """Net price the customer pays per base unit, after discounts, excluding GST."""
    snap = line.snapshot or {}
    return D(str(snap['final_unit_price'])) * D(line.quantity) / D(line.base_quantity)


def start_unit_price(customer_price, start_percent):
    return (D(customer_price) * D(str(start_percent)) / 100).quantize(D('0.000001'), rounding=ROUND_FLOOR)


def lot_start(quantity, unit_price):
    return max(CENT, (D(quantity) * D(unit_price)).quantize(CENT, rounding=ROUND_FLOOR))


def lot_step(start, step_percent):
    return max(CENT, (D(start) * D(str(step_percent)) / 100).quantize(CENT, rounding=ROUND_HALF_UP))


def lot_floor(start, floor_percent):
    return (D(start) * D(str(floor_percent)) / 100).quantize(CENT, rounding=ROUND_CEILING)


def ladder_limits(start, lowest, step_percent, floor_percent):
    """Highest acceptable next bid (one step below the current lowest, or the start) and the floor."""
    basis = D(lowest) if lowest is not None else D(start)
    return (basis - lot_step(start, step_percent)).quantize(CENT, rounding=ROUND_FLOOR), lot_floor(start, floor_percent)


# ----------------------------------------------------------------- policy

def settings_of(policy):
    return {**DEFAULTS, **(policy.settings or {})}


def policy_for(db, company_id):
    return db.scalar(select(m.Policy).where(m.Policy.company_id == company_id))


def _latest_request(db, policy):
    from app.approvals import models as apm
    return db.scalar(select(apm.Request.id).where(apm.Request.company_id == policy.company_id, apm.Request.source == 'auto_sourcing_policy',
        apm.Request.source_id == policy.id).order_by(apm.Request.created_at.desc()).limit(1))


def output_policy(db, policy):
    if not policy:
        return {'exists': False, 'settings': DEFAULTS, 'status': 'draft', 'enabled': False}
    person = lambda ident: db.get(User, ident).full_name if ident else None
    return c.encode({'exists': True, 'id': policy.id, 'status': policy.status, 'enabled': policy.enabled, 'version': policy.version,
        'settings': settings_of(policy), 'buyer_id': policy.buyer_id, 'buyer': person(policy.buyer_id),
        'approved_by': person(policy.approved_by), 'approved_at': policy.approved_at, 'approval_note': policy.approval_note,
        'edited_by': person(policy.edited_by), 'approval_request_id': _latest_request(db, policy)})


def _validate_settings(db, user, settings):
    for key in ('start_percent', 'step_percent', 'floor_percent'):
        if not 0 < D(str(settings[key])) < 100: fail(422, 'auto_sourcing_percent', f'{key.replace("_", " ").capitalize()} must be between 0 and 100.')
    for key in ('start_delay_minutes', 'duration_minutes', 'reschedule_delay_minutes', 'delivery_days', 'minimum_suppliers'):
        if int(settings[key]) < (2 if key == 'minimum_suppliers' else 1): fail(422, 'auto_sourcing_timing', f'{key.replace("_", " ").capitalize()} is too small.')
    if int(settings['local_head_start_minutes']) >= int(settings['start_delay_minutes']):
        fail(422, 'auto_sourcing_head_start', 'The local head start must be shorter than the start delay.')
    for key in ('min_auction_value', 'min_item_value', 'max_auction_value', 'max_daily_value'):
        if settings.get(key) not in (None, '') and D(str(settings[key])) < 0: fail(422, 'auto_sourcing_value', f'{key.replace("_", " ").capitalize()} cannot be negative.')
    low, high = settings.get('min_auction_value'), settings.get('max_auction_value')
    if low not in (None, '') and high not in (None, '') and D(str(low)) > D(str(high)):
        fail(422, 'auto_sourcing_value', 'The minimum value per auction cannot exceed the maximum value per auction.')
    for key in ('marketplace_fee', 'marketplace_award_days', 'marketplace_gateway_fee_percent', 'marketplace_min_budget'):
        if D(str(settings[key] or 0)) < 0: fail(422, 'marketplace_value', f'{key.replace("_", " ").capitalize()} cannot be negative.')
    if not 0 <= D(str(settings['marketplace_deposit_percent'] or 0)) < 100: fail(422, 'marketplace_value', 'The supplier deposit must be between 0 and 100%.')
    if not 0 <= D(str(settings['marketplace_gateway_fee_percent'] or 0)) < 100: fail(422, 'marketplace_value', 'The gateway charge must be between 0 and 100%.')
    if not settings.get('payment_term_id'): fail(422, 'auto_sourcing_terms', 'Choose the payment terms offered in automatic auctions.')
    term = company_record(db, master.PaymentTerm, uuid.UUID(str(settings['payment_term_id'])), user.company_id)
    if not term.is_active: fail(422, 'auto_sourcing_terms', 'Choose active payment terms.')
    if not settings['categories']: fail(422, 'auto_sourcing_categories', 'Map at least one product category to the supplier categories allowed to bid.')
    for row in settings['categories']:
        company_record(db, master.ProductCategory, uuid.UUID(str(row['product_category_id'])), user.company_id)
        if not row.get('supplier_category_ids'): fail(422, 'auto_sourcing_categories', 'Every mapped product category needs at least one supplier category.')
        for ident in row['supplier_category_ids']: company_record(db, master.SupplierCategory, uuid.UUID(str(ident)), user.company_id)


def save_policy(db, user, data):
    settings = {**DEFAULTS, **{k: v for k, v in data.settings.items() if k in DEFAULTS}}
    _validate_settings(db, user, settings)
    buyer = company_record(db, User, data.buyer_id, user.company_id)
    if not (buyer.is_active and c.permitted(buyer, 'srm.write') and c.permitted(buyer, 'auctions.write') and c.permitted(buyer, 'auctions.publish')):
        fail(422, 'auto_sourcing_buyer', 'The buyer needs active purchasing, auction editing and publishing access.')
    policy = policy_for(db, user.company_id)
    if policy:
        if data.version != policy.version: fail(409, 'stale_version', 'The policy changed. Reload it before saving.')
        if policy.status == 'pending_approval': fail(409, 'auto_sourcing_pending', 'The policy is awaiting approval. Withdraw it before editing.')
        policy.version += 1
    else:
        policy = m.Policy(company_id=user.company_id, created_by=user.id, buyer_id=buyer.id, edited_by=user.id)
        db.add(policy)
    # Any change needs a fresh independent approval before automation resumes.
    policy.settings = c.encode(settings); policy.buyer_id = buyer.id; policy.edited_by = user.id
    policy.status = 'draft'; policy.approved_by = None; policy.approved_at = None; policy.approval_note = ''; policy.enabled = bool(data.enabled)
    db.flush()
    return output_policy(db, policy)


def submit_policy(db, user, data):
    """Send the saved policy to the central approval inbox."""
    from app.approvals.service import ensure
    policy = policy_for(db, user.company_id)
    if not policy: fail(404, 'auto_sourcing_policy', 'Save an auto-sourcing policy first.')
    if policy.version != data.version: fail(409, 'stale_version', 'The policy changed. Reload it before submitting.')
    if policy.status not in ('draft', 'rejected'): fail(409, 'auto_sourcing_state', 'Only a draft or rejected policy can be submitted for approval.')
    _validate_settings(db, user, settings_of(policy))
    policy.status = 'pending_approval'; policy.edited_by = user.id; policy.approval_note = ''; policy.version += 1
    db.flush()
    request = ensure(db, 'auto_sourcing_policy', policy)
    if not request: fail(409, 'auto_sourcing_route', 'The policy could not be routed for approval.')
    return output_policy(db, policy)


def withdraw_policy(db, user, data):
    """Take a pending policy back to draft; the open approval request is superseded."""
    from app.approvals.service import ensure
    policy = policy_for(db, user.company_id)
    if not policy: fail(404, 'auto_sourcing_policy', 'No auto-sourcing policy exists.')
    if policy.version != data.version: fail(409, 'stale_version', 'The policy changed. Reload it.')
    if policy.status != 'pending_approval': fail(409, 'auto_sourcing_state', 'Only a policy awaiting approval can be withdrawn.')
    policy.status = 'draft'; policy.version += 1; db.flush()
    ensure(db, 'auto_sourcing_policy', policy, data=None)
    return output_policy(db, policy)


def review_policy(db, policy, data, user):
    """Final decision, called by the central approval engine after its own independence checks."""
    if policy.version != data.version: fail(409, 'stale_version', 'The policy changed. Refresh the inbox.')
    if policy.status != 'pending_approval': fail(409, 'auto_sourcing_state', 'This policy is not awaiting approval.')
    if user.id in (policy.created_by, policy.edited_by, policy.buyer_id):
        fail(403, 'auto_sourcing_independent', 'An independent manager, not the author or the named buyer, must approve the policy.')
    if not (c.permitted(user, 'auctions.approve') and c.permitted(user, 'srm.approve')):
        fail(403, 'permission_denied', 'Auction and purchasing approval authority are required.')
    note = (data.note or '').strip()
    if data.decision == 'reject':
        if len(note) < 5: fail(422, 'auto_sourcing_note', 'Explain why the policy is rejected.')
        policy.status = 'rejected'; policy.approved_by = None; policy.approved_at = None; policy.approval_note = note
    else:
        _validate_settings(db, user, settings_of(policy))
        policy.status = 'approved'; policy.approved_by = user.id; policy.approved_at = utcnow(); policy.approval_note = note or 'Approved'
    policy.version += 1
    db.flush()
    return output_policy(db, policy)


def approval_summary(db, policy):
    """Read-only view of the policy for the approval inbox."""
    settings = settings_of(policy)
    term = db.get(master.PaymentTerm, uuid.UUID(str(settings['payment_term_id']))) if settings.get('payment_term_id') else None
    inr = lambda value: f'INR {value}' if value not in (None, '') else 'No limit'
    mapping = []
    for row in settings['categories']:
        category = db.get(master.ProductCategory, uuid.UUID(str(row['product_category_id'])))
        suppliers = [db.get(master.SupplierCategory, uuid.UUID(str(i))) for i in row.get('supplier_category_ids', [])]
        mapping.append(f"{category.name if category else 'Unknown'} -> {', '.join(s.name for s in suppliers if s)}")
    return {'buyer': db.get(User, policy.buyer_id).full_name, 'submitted_by': db.get(User, policy.edited_by).full_name,
        'automation': 'Enabled once approved' if policy.enabled else 'Disabled (approval only)', 'payment_terms': term.name if term else 'Not set',
        'starting_price': f"{settings['start_percent']}% of the customer's discounted price",
        'bid_step': f"{settings['step_percent']}% of the item starting price below the current lowest bid",
        'floor_price': f"{settings['floor_percent']}% of the item starting price",
        'bidding_opens': f"{settings['start_delay_minutes']} minutes after the order", 'auction_length': f"{settings['duration_minutes']} minutes",
        'local_supplier_head_start': f"{settings['local_head_start_minutes']} minutes",
        'when_no_bids': f"Next slot after {settings['reschedule_delay_minutes']} minutes, at most {settings['max_reschedules']} times, then the buyer is notified",
        'delivery': f"{settings['delivery_days']} days after the auction closes", 'minimum_qualified_suppliers': settings['minimum_suppliers'],
        'minimum_per_auction': inr(settings.get('min_auction_value')), 'minimum_per_item': inr(settings.get('min_item_value')),
        'maximum_per_auction': inr(settings.get('max_auction_value')), 'maximum_per_day': inr(settings.get('max_daily_value')),
        'customer_auctions': (f"Enabled · customer fee ₹{settings['marketplace_fee']} (incl. GST, non-refundable) · supplier deposit {settings['marketplace_deposit_percent']}% of the starting price "
            f"· award within {settings['marketplace_award_days']} days · gateway charge {settings['marketplace_gateway_fee_percent']}% deducted from refunds") if settings['marketplace_enabled'] else 'Disabled',
        'category_mapping': mapping}


def suspend_policy(db, user, data):
    policy = policy_for(db, user.company_id)
    if not policy: fail(404, 'auto_sourcing_policy', 'No auto-sourcing policy exists.')
    if policy.version != data.version: fail(409, 'stale_version', 'The policy changed. Reload it.')
    policy.enabled = False; policy.status = 'suspended' if policy.status == 'approved' else policy.status; policy.version += 1
    db.flush()
    return output_policy(db, policy)


# ----------------------------------------------------------------- automation

def _actors(db, policy):
    buyer, approver = db.get(User, policy.buyer_id), db.get(User, policy.approved_by) if policy.approved_by else None
    reasons = []
    if not (buyer and buyer.is_active and all(c.permitted(buyer, p) for p in ('srm.write', 'auctions.write', 'auctions.publish'))):
        reasons.append('The policy buyer is inactive or lost purchasing/auction access.')
    if not (approver and approver.is_active and c.permitted(approver, 'auctions.approve') and c.permitted(approver, 'srm.approve')):
        reasons.append('The policy approver is inactive or lost approval authority.')
    if approver and buyer and approver.id == buyer.id: reasons.append('The approver must be independent of the buyer.')
    return buyer, approver, reasons


def _category_of(product):
    return product.subcategory_id or product.category_id


def _mapping(settings, product):
    by_id = {str(r['product_category_id']): r for r in settings['categories']}
    return by_id.get(str(product.subcategory_id)) or by_id.get(str(product.category_id))


def intake(db, policy, buyer):
    """Record unmet storefront demand once per order line and group it into batches."""
    settings = settings_of(policy); created = []
    seen = select(m.Line.order_line_id).where(m.Line.company_id == policy.company_id)
    orders = db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id == policy.company_id, sales.SalesOrder.source == 'ecommerce',
        sales.SalesOrder.status.in_(['confirmed', 'credit_approved'])).order_by(sales.SalesOrder.confirmed_at, sales.SalesOrder.id))
    for order in orders:
        plan = order.fulfilment or {}
        if not plan.get('requires_acknowledgement') or not plan.get('warehouse_ids'): continue
        warehouse_id = uuid.UUID(plan['warehouse_ids'][0])
        short = {row['product_id']: D(str(row['unavailable_quantity'])) for row in plan.get('lines', []) if D(str(row.get('unavailable_quantity', 0))) > 0}
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id == order.id, sales.OrderLine.id.notin_(seen))):
            if str(line.product_id) not in short: continue
            product = db.get(master.Product, line.product_id)
            mapping = _mapping(settings, product)
            if not mapping or not product.is_active or not product.procurement_eligible: continue
            base_short = min(D(line.base_quantity), short[str(line.product_id)] * D(product.sales_conversion_factor or 1))
            if base_short <= 0: continue
            batch = db.scalar(select(m.Batch).where(m.Batch.company_id == policy.company_id, m.Batch.status == 'sourcing',
                m.Batch.warehouse_id == warehouse_id, m.Batch.category_id == _category_of(product)))
            if not batch:
                batch = m.Batch(company_id=policy.company_id, policy_id=policy.id, policy_version=policy.version, warehouse_id=warehouse_id,
                    category_id=_category_of(product), status='sourcing', slot_at=utcnow(), detail={}); db.add(batch); db.flush()
            price = customer_base_price(line)
            row = m.Line(company_id=policy.company_id, batch_id=batch.id, order_id=order.id, order_line_id=line.id, product_id=product.id,
                requirement_id=None, base_quantity=base_short, customer_unit_price=price, start_unit_price=start_unit_price(price, settings['start_percent']))
            db.add(row); created.append(row)
    db.flush()
    return created


def mapped_supplier_categories(db, policy, category_id):
    """Supplier categories allowed for a product category: the closest mapped ancestor wins (works for any tree depth)."""
    by_id = {str(r['product_category_id']): set(map(str, r['supplier_category_ids'])) for r in settings_of(policy)['categories']}
    seen, ident = set(), category_id
    while ident and str(ident) not in seen:
        if str(ident) in by_id: return by_id[str(ident)]
        seen.add(str(ident)); category = db.get(master.ProductCategory, ident); ident = category.parent_id if category else None
    return set()


def suppliers_for_category(db, policy, category_id, area):
    """Approved suppliers in a mapped category with an active bidding contact; local = same city or state as `area`."""
    from app.auctions.participants import supplier_reasons
    mapped = mapped_supplier_categories(db, policy, category_id)
    area = {(v or '').strip().casefold() for v in area} - {''}
    result = []
    for supplier in db.scalars(select(master.Supplier).where(master.Supplier.company_id == policy.company_id, master.Supplier.status == 'approved', master.Supplier.is_active)):
        allowed = [cat for cat in supplier.supplied_categories if cat.is_active and str(cat.id) in mapped]
        if not allowed or supplier_reasons(db, supplier): continue
        contacts = [u for u in db.scalars(select(User).join(procurement.SupplierAccess, procurement.SupplierAccess.user_id == User.id).where(
            procurement.SupplierAccess.company_id == policy.company_id, procurement.SupplierAccess.supplier_id == supplier.id,
            procurement.SupplierAccess.is_active, User.is_active)) if c.permitted(u, 'srm.portal') and c.permitted(u, 'auctions.bid')]
        if not contacts: continue
        place = {(supplier.address or {}).get(k, '').strip().casefold() for k in ('city', 'state')} - {''}
        result.append({'supplier': supplier, 'category': allowed[0], 'contacts': contacts, 'local': bool(area & place)})
    return result


def _qualified_suppliers(db, policy, batch):
    warehouse = db.get(master.Warehouse, batch.warehouse_id)
    return suppliers_for_category(db, policy, batch.category_id, [(warehouse.address or {}).get(k, '') for k in ('city', 'state')])


def _escalate(db, batch, buyer, reason):
    from app.work.service import notice
    batch.status = 'escalated'; batch.detail = c.encode({**(batch.detail or {}), 'escalation': reason}); batch.version += 1
    notice(db, batch.company_id, buyer, f'auto-sourcing:{batch.id}:{batch.version}:escalated', 'Auto-sourcing needs a buyer',
        reason + ' Source these storefront shortfalls through the standard requisition / RFQ process.', '/auctions', 'auctions.view')


def _requisition(db, batch, rows, buyer, approver, settings, now):
    from app.procurement import sourcing, schemas as ps, common as p
    from app.procurement.purchasing import review
    needed_on = (now + timedelta(minutes=int(settings['start_delay_minutes']) + int(settings['duration_minutes'])) + timedelta(days=int(settings['delivery_days']) + 1)).date()
    lines = []
    for product_id, group in _by_product(rows).items():
        product = db.get(master.Product, product_id)
        quantity = sum((r.base_quantity for r in group), D(0))
        req = procurement.Requirement(company_id=batch.company_id, product_id=product_id, warehouse_id=batch.warehouse_id, uom_id=product.uom_id,
            order_id=group[0].order_id, source_key=f'auto-sourcing:{batch.id}:{product_id}', reason='storefront_shortfall', quantity=quantity,
            status='open', needed_on=needed_on, note='Storefront order shortfall sourced by reverse auction',
            data=c.encode({'automatic': True, 'auto_sourcing_batch_id': batch.id, 'orders': sorted({str(r.order_id) for r in group})}), created_by=buyer.id)
        db.add(req); db.flush()
        for r in group: r.requirement_id = req.id
        lines.append({'requirement_id': req.id, 'quantity': quantity})
    result = sourcing.requisition(db, ps.Requisition(command_id=uuid.uuid4(), needed_on=needed_on, lines=lines), buyer)
    item = p.doc(db, uuid.UUID(str(result['id'])), buyer, 'requisition')
    item.data = c.encode({**item.data, 'automatic': True, 'auto_sourcing_batch_id': batch.id})
    item.status = 'pending_approval'; item.version += 1; db.flush()
    review(db, item, SimpleNamespace(version=item.version, decision='approve', command_id=uuid.uuid4(),
        note=f'Approved under the auto-sourcing policy approved by {approver.full_name}: storefront shortfall, no stock available.'), approver)
    return item, needed_on


def _amount(value):
    return None if value in (None, '') else D(str(value))


def item_values(rows):
    """Starting value per product, exactly as the auction lot will be priced."""
    return {pid: lot_start(sum((D(r.base_quantity) for r in group), D(0)), min(r.start_unit_price for r in group)) for pid, group in _by_product(rows).items()}


def _by_product(rows):
    grouped = {}
    for r in rows: grouped.setdefault(r.product_id, []).append(r)
    return grouped


def _configure(db, batch, rows, pr, needed_on, buyer, settings, opens_at, item=None):
    from app.auctions import schemas as s, service as v
    from app.procurement import common as p
    category = db.get(master.ProductCategory, batch.category_id)
    prices = {pid: min(r.start_unit_price for r in group) for pid, group in _by_product(rows).items()}
    lots = []
    for line in p.rows(db, pr):
        product = db.get(master.Product, line.product_id)
        start = lot_start(line.base_quantity, prices[line.product_id])
        lots.append({'name': f'{product.code} · {product.name}'[:120], 'source_line_ids': [str(line.id)],
            'specifications': (product.description or product.name)[:4000], 'starting_price': str(start)})
    step = min(lot_step(D(l['starting_price']), settings['step_percent']) for l in lots)
    closes_at = opens_at + timedelta(minutes=int(settings['duration_minutes']))
    required_on = max(needed_on, (closes_at + timedelta(seconds=120 * 5)).date() + timedelta(days=int(settings['delivery_days'])))
    data = s.Configuration(command_id=uuid.uuid4(), version=item.version if item else None,
        title=f'{category.name}: storefront demand for {db.get(master.Warehouse, batch.warehouse_id).name}'[:200],
        description='Automatic reverse auction for storefront demand that is not in stock. Customer identity is never disclosed.',
        owner_id=buyer.id, source_id=pr.id, payment_term_id=uuid.UUID(str(settings['payment_term_id'])), required_on=required_on,
        opens_at=opens_at, closes_at=closes_at, timezone='Asia/Kolkata', minimum_suppliers=int(settings['minimum_suppliers']),
        reduction_type='amount', minimum_reduction=step, extension_window_seconds=120, extension_duration_seconds=120, maximum_extensions=5, lots=lots)
    result = v.save(db, data, buyer, item)
    auction = v.own(db, uuid.UUID(str(result['id'])), buyer)
    auction.config = {**auction.config, 'auto_sourcing': c.encode({'batch_id': batch.id, 'policy_id': batch.policy_id, 'policy_version': batch.policy_version,
        'start_percent': settings['start_percent'], 'step_percent': settings['step_percent'], 'floor_percent': settings['floor_percent'],
        'reduction_basis': 'market_lowest_lot_bid', 'public_board': True})}
    db.flush()
    return auction


def _approve_and_publish(db, auction, buyer, approver, policy):
    from app.auctions import service as v
    v.act(db, auction, SimpleNamespace(version=auction.version, note='Submitted by auto-sourcing'), buyer, 'submit')
    v.review(db, auction, SimpleNamespace(version=auction.version, decision='approve',
        note=f'Approved under auto-sourcing policy v{policy.version} approved by {approver.full_name}.'), approver)
    v.act(db, auction, SimpleNamespace(version=auction.version, note='Published by auto-sourcing'), buyer, 'publish')


def _invite(db, auction, entries, buyer, approver):
    from app.auctions import participants as pt, schemas as s
    invited = 0
    for entry in entries:
        for contact in entry['contacts']:
            try:
                with db.begin_nested():
                    part = pt.invite(db, auction, s.Invite(command_id=uuid.uuid4(), revision=auction.revision, supplier_id=entry['supplier'].id, contact_id=contact.id), buyer)
                    row = db.get(__import__('app.auctions.models', fromlist=['Participant']).Participant, uuid.UUID(str(part['id'])))
                    pt.qualify(db, row, auction, s.Qualification(command_id=uuid.uuid4(), version=row.version, decision='qualified',
                        note='Qualified by the approved auto-sourcing category mapping.',
                        coverage=[s.CategoryCoverage(product_category_id=pc['id'], supplier_category_id=entry['category'].id) for pc in pt.requirements(db, auction)]), approver)
                    invited += 1
            except Exception as error:  # one ineligible contact must not stop the others
                logger.info('Auto-sourcing invitation skipped: %s', getattr(error, 'detail', error))
    return invited


def launch(db, policy, batch, buyer, approver, now):
    settings = settings_of(policy)
    rows = list(db.scalars(select(m.Line).where(m.Line.batch_id == batch.id)))
    if not rows: batch.status = 'failed'; return
    values = item_values(rows)
    min_item, min_total = _amount(settings.get('min_item_value')), _amount(settings.get('min_auction_value'))
    ready = {pid for pid, value in values.items() if min_item is None or value >= min_item}
    total = sum((values[pid] for pid in ready), D(0))
    if not ready or (min_total is not None and total < min_total):
        waiting = (f'Waiting for more demand: ₹{total} of the ₹{min_total} minimum per auction' if min_total is not None and ready
            else f'Waiting for more demand: no item has reached the ₹{min_item} minimum per item yet')
        if (batch.detail or {}).get('waiting') != waiting or batch.total_start != total:
            batch.detail = c.encode({**(batch.detail or {}), 'waiting': waiting}); batch.total_start = total; batch.version += 1
        return
    if len(ready) < len(values):  # items below the per-item minimum keep collecting demand in a fresh batch
        carry = m.Batch(company_id=batch.company_id, policy_id=batch.policy_id, policy_version=batch.policy_version, warehouse_id=batch.warehouse_id,
            category_id=batch.category_id, status='sourcing', slot_at=now, detail={}); db.add(carry); db.flush()
        for r in rows:
            if r.product_id not in ready: r.batch_id = carry.id
        rows = [r for r in rows if r.product_id in ready]
    batch.detail = c.encode({k: v for k, v in (batch.detail or {}).items() if k != 'waiting'}); batch.total_start = total
    if settings['max_auction_value'] and total > D(str(settings['max_auction_value'])):
        return _escalate(db, batch, buyer, f'Starting value ₹{total} exceeds the policy limit per auction.')
    if settings['max_daily_value']:
        today = db.scalar(select(func.coalesce(func.sum(m.Batch.total_start), 0)).where(m.Batch.company_id == policy.company_id,
            m.Batch.status.in_(['scheduled', 'rescheduled', 'closed']), func.date(m.Batch.slot_at) == now.date()))
        if D(today) + total > D(str(settings['max_daily_value'])):
            return _escalate(db, batch, buyer, 'Today’s auto-sourcing value limit would be exceeded.')
    entries = _qualified_suppliers(db, policy, batch)
    if len(entries) < int(settings['minimum_suppliers']):
        return _escalate(db, batch, buyer, f'Only {len(entries)} qualified supplier(s) for this category; the policy needs {settings["minimum_suppliers"]}.')
    pr, needed_on = _requisition(db, batch, rows, buyer, approver, settings, now)
    opens_at = now + timedelta(minutes=int(settings['start_delay_minutes']))
    auction = _configure(db, batch, rows, pr, needed_on, buyer, settings, opens_at)
    _approve_and_publish(db, auction, buyer, approver, policy)
    local = [e for e in entries if e['local']]; others = [e for e in entries if not e['local']]
    head_start = int(settings['local_head_start_minutes']) if local else 0
    _invite(db, auction, local or others, buyer, approver)
    batch.requisition_id = pr.id; batch.auction_id = auction.id; batch.status = 'scheduled'; batch.slot_at = opens_at
    batch.detail = c.encode({**(batch.detail or {}), 'invite_others_at': (now + timedelta(minutes=head_start)).isoformat() if local and others else None,
        'deferred_supplier_ids': [str(e['supplier'].id) for e in others] if local else []})
    batch.version += 1


def follow_up(db, policy, batch, buyer, approver, now):
    from app.auctions import models as am, service as v
    from datetime import datetime
    auction = db.get(am.Auction, batch.auction_id)
    if not auction: return
    detail = batch.detail or {}
    if detail.get('invite_others_at') and datetime.fromisoformat(detail['invite_others_at']) <= now and auction.status == 'scheduled':
        deferred = set(detail.get('deferred_supplier_ids', []))
        _invite(db, auction, [e for e in _qualified_suppliers(db, policy, batch) if str(e['supplier'].id) in deferred], buyer, approver)
        batch.detail = c.encode({**detail, 'invite_others_at': None, 'deferred_supplier_ids': []}); batch.version += 1
    if auction.status == 'cancelled':
        batch.status = 'failed'; batch.version += 1; return
    if auction.status != 'closed': return
    if not v.retryable_closed(db, auction):
        from app.work.service import notice
        batch.status = 'closed'; batch.version += 1
        notice(db, batch.company_id, buyer, f'auto-sourcing:{batch.id}:awardable', f'{auction.code}: bids received',
            'The automatic reverse auction closed with valid bids. Review and award to raise the purchase order.', '/auctions', 'auctions.view')
        return
    settings = settings_of(policy)
    if batch.reschedules >= int(settings['max_reschedules']):
        return _escalate(db, batch, buyer, f'{auction.code} received no valid bids after {batch.reschedules} reschedule(s).')
    # No valid bids: next slot, same demand, fresh approval under the standing policy.
    v.act(db, auction, SimpleNamespace(version=auction.version, note='No valid bids; rescheduled to the next slot by auto-sourcing.'), buyer, 'revise')
    from app.procurement import common as p
    pr = p.doc(db, batch.requisition_id, buyer, 'requisition')
    rows = list(db.scalars(select(m.Line).where(m.Line.batch_id == batch.id)))
    opens_at = now + timedelta(minutes=int(settings['reschedule_delay_minutes']))
    auction = _configure(db, batch, rows, pr, pr.due_on or now.date(), buyer, settings, opens_at, auction)
    _approve_and_publish(db, auction, buyer, approver, policy)
    _invite(db, auction, _qualified_suppliers(db, policy, batch), buyer, approver)
    batch.reschedules += 1; batch.slot_at = opens_at; batch.status = 'scheduled'; batch.version += 1


def sweep_company(db, company_id, now=None):
    policy = policy_for(db, company_id)
    if not policy or policy.status != 'approved' or not policy.enabled: return {'ran': False}
    buyer, approver, reasons = _actors(db, policy)
    if reasons:
        logger.warning('Auto-sourcing paused for company %s: %s', company_id, ' '.join(reasons)); return {'ran': False, 'reasons': reasons}
    c.lock(db, buyer)
    now = now or utcnow()
    intake(db, policy, buyer)
    launched = 0
    for batch in list(db.scalars(select(m.Batch).where(m.Batch.company_id == company_id, m.Batch.status == 'sourcing'))):
        try:
            with db.begin_nested(): launch(db, policy, batch, buyer, approver, now)
            launched += batch.status == 'scheduled'
        except Exception as error:
            reason = getattr(error, 'detail', {}).get('message') if isinstance(getattr(error, 'detail', None), dict) else str(error)
            with db.begin_nested(): _escalate(db, batch, buyer, f'Automatic launch failed: {reason}')
    for batch in list(db.scalars(select(m.Batch).where(m.Batch.company_id == company_id, m.Batch.status.in_(['scheduled', 'rescheduled'])))):
        try:
            with db.begin_nested(): follow_up(db, policy, batch, buyer, approver, now)
        except Exception as error:
            reason = getattr(error, 'detail', {}).get('message') if isinstance(getattr(error, 'detail', None), dict) else str(error)
            with db.begin_nested(): _escalate(db, batch, buyer, f'Automatic reschedule failed: {reason}')
    db.flush()
    return {'ran': True, 'launched': launched}


def sweep():
    from app.db.session import SessionLocal
    from app.db.models import Company
    with SessionLocal() as db:
        companies = list(db.scalars(select(m.Policy.company_id).where(m.Policy.status == 'approved', m.Policy.enabled)))
    for company in companies:
        with SessionLocal() as db:
            if not db.scalar(select(Company.id).where(Company.id == company, Company.is_active).with_for_update(skip_locked=True)): continue
            try:
                sweep_company(db, company); db.commit()
            except Exception:
                db.rollback(); logger.exception('Auto-sourcing sweep failed for company %s; it will retry.', company)


def batches(db, user, page=1):
    rows = list(db.scalars(select(m.Batch).where(m.Batch.company_id == user.company_id).order_by(m.Batch.created_at.desc()).offset((page - 1) * 25).limit(25)))
    from app.auctions import models as am
    out = []
    for b in rows:
        auction = db.get(am.Auction, b.auction_id) if b.auction_id else None
        out.append(c.encode({'id': b.id, 'status': b.status, 'category': db.get(master.ProductCategory, b.category_id).name,
            'warehouse': db.get(master.Warehouse, b.warehouse_id).name, 'auction_id': b.auction_id, 'auction_code': auction.code if auction else None,
            'auction_status': auction.status if auction else None, 'reschedules': b.reschedules, 'slot_at': b.slot_at, 'total_start': b.total_start,
            'lines': db.scalar(select(func.count(m.Line.id)).where(m.Line.batch_id == b.id)), 'escalation': (b.detail or {}).get('escalation'), 'waiting': (b.detail or {}).get('waiting'), 'created_at': b.created_at}))
    return {'items': out, 'page': page}


# ----------------------------------------------------------------- public board

def board(db, slug):
    from app.commerce import models as cm
    from app.auctions import models as am, live
    store = db.scalar(select(cm.Store).where(cm.Store.slug == slug, cm.Store.is_enabled))
    if not store: fail(404, 'auction_board_not_found', 'This auction board is not available.')
    items = []
    auctions = db.scalars(select(am.Auction).where(am.Auction.company_id == store.company_id, am.Auction.status.in_(['scheduled', 'live', 'closed']),
        am.Auction.config['auto_sourcing'].isnot(None)).order_by(am.Auction.created_at.desc()).limit(60))
    for auction in auctions:
        cfg = auction.config; auto = cfg.get('auto_sourcing') or {}
        if not auto.get('public_board'): continue
        row = db.scalar(select(am.Round).where(am.Round.auction_id == auction.id, am.Round.revision == auction.revision))
        latest, _ = live.standings(db, auction)
        lowest = {}
        for bid in latest.values():
            for price in bid.prices:
                lowest[price['lot']] = min(lowest.get(price['lot'], D(price['amount'])), D(price['amount']))
        warehouse = db.get(master.Warehouse, uuid.UUID(cfg['warehouse_id']))
        lines = {line['id']: line for line in cfg['lines']}
        lots = []
        for index, lot in enumerate(cfg['lots']):
            start = D(lot['starting_price'])
            next_max, floor = ladder_limits(start, lowest.get(index), auto['step_percent'], auto['floor_percent'])
            items_ = [lines[i] for i in lot['source_line_ids'] if i in lines]
            lots.append({'name': lot['name'], 'specifications': lot['specifications'], 'starting_price': str(start),
                'current_lowest': str(lowest[index]) if index in lowest else None, 'next_bid_at_most': str(max(next_max, floor)), 'floor': str(floor),
                'step': str(lot_step(start, auto['step_percent'])), 'items': [{'product': i['product'], 'quantity': i['quantity'], 'uom': i['uom']} for i in items_]})
        phase = row.phase if row else ('upcoming' if auction.status == 'scheduled' else auction.status)
        items.append(c.encode({'code': auction.code, 'title': auction.title, 'status': auction.status, 'phase': phase,
            'opens_at': cfg['opens_at'], 'closes_at': row.closes_at.isoformat() if row and row.closes_at else cfg['closes_at'],
            'timezone': cfg['timezone'], 'required_on': cfg['required_on'], 'payment_term': cfg.get('payment_term'),
            'delivery_area': ', '.join(v for v in [(warehouse.address or {}).get('city'), (warehouse.address or {}).get('state')] if v) or 'India',
            'category': auction.title.split(':')[0], 'bids': sum(1 for _ in latest), 'revision': auction.revision, 'lots': lots}))
    from app.marketplace.service import board_items
    items.extend(board_items(db, store.company_id))
    return {'store': {'title': store.title, 'slug': store.slug}, 'items': items,
        'rules': {'note': 'Each bid must be at least one step below the current lowest bid for that item; bids below the floor are not accepted. Only qualified, invited suppliers can bid.'}}
