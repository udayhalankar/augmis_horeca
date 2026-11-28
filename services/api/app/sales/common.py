import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from app.admin.models import CompanySettings
from app.core.security import fail
from app.db.models import Company, User, utcnow
from app.masters import models as master
from app.masters.service import audit, company_record
from app.pricing.engine import calculate_basket, round_to
from app.pricing.schemas import BasketInput
from app.services.access import permission_codes
from . import models as m, schemas as s

D = Decimal
NEXT = {'credit_approved': 'allocated', 'allocated': 'picking', 'picking': 'packed', 'packed': 'dispatched', 'dispatched': 'delivered', 'delivered': 'closed'}


def permitted(user, code): return code in permission_codes(user)
def all_access(user): return permitted(user, 'sales.all.view') or permitted(user, 'sales.manage')
def lock(db, user):
    db.execute(select(Company.id).where(Company.id == user.company_id).with_for_update()).scalar_one()
def encode(value): return jsonable_encoder(value, custom_encoder={Decimal: str})
def digest(value): return hashlib.sha256(json.dumps(encode(value), sort_keys=True, separators=(',', ':')).encode()).hexdigest()
def today(db, user):
    settings = db.get(CompanySettings, user.company_id)
    return utcnow().astimezone(ZoneInfo(settings.timezone if settings else 'Asia/Kolkata')).date()

def query(model, user):
    statement = select(model).where(model.company_id == user.company_id)
    if not all_access(user): statement = statement.where(model.executive_id == user.id)
    return statement

def document(db, model, ident, user):
    item = db.scalar(query(model, user).where(model.id == ident))
    if not item: fail(404, 'sales_not_found', 'This sales document is unavailable.')
    return item

def customer(db, ident, user, active=True):
    item = company_record(db, master.Customer, ident, user.company_id)
    if not all_access(user) and item.sales_executive_id != user.id:
        fail(404, 'customer_unavailable', 'This customer is not assigned to you.')
    if active and (not item.is_active or item.status == 'blocked'):
        fail(409, 'customer_blocked', 'This customer is inactive or blocked.')
    return item

def assigned_executive(db, subject, requested, user):
    ident = requested or subject.sales_executive_id or user.id
    if not permitted(user, 'sales.manage') and ident != user.id:
        fail(403, 'assignment_denied', 'You can create sales documents only for your assigned accounts.')
    if subject.sales_executive_id and ident != subject.sales_executive_id:
        fail(422, 'assignment_mismatch', 'Use the customer’s assigned sales executive.')
    person = company_record(db, User, ident, user.company_id)
    if not person.is_active or not permitted(person, 'sales.write'):
        fail(422, 'invalid_executive', 'Choose an active sales executive.')
    return person.id

def event(db, user, action, quote=None, order=None, revision=None, note='', reference='', details=None):
    row = m.SalesEvent(company_id=user.company_id, actor_id=user.id, quotation_id=quote.id if quote else None,
        order_id=order.id if order else None, revision_id=revision.id if revision else None, action=action,
        note=note, evidence_reference=reference, details=encode(details or {}))
    db.add(row)
    from app.business_events.service import emit
    mapping={'order.confirmed':'sales_order.confirmed','order.packed':'packing.completed','order.delivered':'order.delivered'}
    if order and action in mapping:
        db.flush()
        emit(db,user,mapping[action],'sales_order',order.id,{'order_id':order.id,'reference':order.code},'sales-event:'+str(row.id))
    if order and action=='order.picking':
        db.flush()
        from app.wms.models import Reservation
        if not db.scalar(select(Reservation.id).where(Reservation.company_id==user.company_id,Reservation.order_id==order.id,Reservation.status=='reserved').limit(1)):
            emit(db,user,'pick.completed','sales_order',order.id,{'order_id':order.id,'reference':order.code},'pick-event:'+str(row.id),inline=True)
    return row


def history(db, user, item):
    condition = m.SalesEvent.quotation_id == item.id if isinstance(item, m.Quotation) else m.SalesEvent.order_id == item.id
    rows = db.scalars(select(m.SalesEvent).where(m.SalesEvent.company_id == user.company_id, condition).order_by(m.SalesEvent.created_at, m.SalesEvent.id))
    return [{'id': row.id, 'action': row.action, 'actor': company_record(db, User, row.actor_id, user.company_id).full_name if row.actor_id else 'Repeat-order scheduler',
             'note': row.note, 'evidence_reference': row.evidence_reference, 'created_at': row.created_at, 'details': row.details} for row in rows]

def command(db, user, request_id, key, data, execute):
    lock(db, user)
    fingerprint = digest({'path': key, 'body': data.model_dump(mode='json')})
    receipt = db.scalar(select(m.SalesCommandReceipt).where(m.SalesCommandReceipt.company_id == user.company_id,
        m.SalesCommandReceipt.actor_id == user.id, m.SalesCommandReceipt.command_id == data.command_id))
    if receipt:
        compatible = False
        if receipt.fingerprint != fingerprint and key.startswith('auctions.'):
            legacy=data.model_dump(mode='json')
            if legacy.get('savings_baseline') is None:
                legacy.pop('savings_baseline',None)
                compatible=digest({'path':key,'body':legacy})==receipt.fingerprint
            if legacy.get('evaluation_policy') is None and str(legacy.get('charges_tax_rate','0'))=='0':
                legacy.pop('evaluation_policy',None);legacy.pop('charges_tax_rate',None)
                compatible=compatible or digest({'path':key,'body':legacy})==receipt.fingerprint
        if receipt.fingerprint!=fingerprint and key=='srm.requirements' and not getattr(data,'purpose_reference',''):
            legacy=data.model_dump(mode='json');legacy.pop('purpose_reference',None)
            compatible=digest({'path':key,'body':legacy})==receipt.fingerprint
        if receipt.fingerprint != fingerprint and key.startswith('wms.'):
            # Step 8 adds optional PO provenance to existing Step 7 stock forms.
            # An absent/null new field must not invalidate an old command receipt.
            legacy = data.model_dump(mode='json')
            for field in ('purchase_order_id','asn_id','receipt_line_id'):
                if legacy.get(field) is None:legacy.pop(field,None)
            for line in legacy.get('lines',[]):
                if isinstance(line,dict) and line.get('purchase_order_line_id') is None:line.pop('purchase_order_line_id',None)
            compatible = digest({'path':key,'body':legacy}) == receipt.fingerprint
        if receipt.fingerprint != fingerprint and not compatible: fail(409, 'command_conflict', 'This command ID was already used with different data.')
        return receipt.result
    from app.migration.service import guard as migration_guard
    migration_guard(db, user, key)
    result = encode(execute())
    from app.finance.integration import sync as finance_sync
    finance_sync(db, user)
    from app.approvals.service import sync as approval_sync
    approval_sync(db,user.company_id)
    db.add(m.SalesCommandReceipt(company_id=user.company_id, actor_id=user.id, command_id=data.command_id, fingerprint=fingerprint, result=result))
    audit(db, user, request_id, 'sales.' + key[:90], 'sales-command', data.command_id,
          after={'document_id': result.get('id'), 'code': result.get('code'), 'status': result.get('status'), 'version': result.get('version')})
    db.commit()
    return result


def build_snapshot(db, data, user, valid_until=None, customer_checkout=False):
    if customer_checkout:
        from app.commerce.service import identity
        _, subject, _ = identity(db, user, ordering=True)
        if subject.id != data.customer_id or data.source != "ecommerce": fail(403, "customer_scope", "This checkout belongs to another account.")
        person = company_record(db, User, subject.sales_executive_id, user.company_id) if subject.sales_executive_id else None
        if not person or not person.is_active or not permitted(person, "sales.write"): fail(409, "executive_required", "Your account needs an active assigned sales executive. Contact your account team.")
        executive_id = person.id
    else:
        subject = customer(db, data.customer_id, user)
        executive_id = assigned_executive(db, subject, data.executive_id, user)
    if data.source == 'crm' and not permitted(user, 'crm.view'): fail(403, 'channel_denied', 'CRM access is required for CRM orders.')
    if data.source == 'ecommerce' and not permitted(user, 'commerce.view'): fail(403, 'channel_denied', 'Commerce access is required for e-commerce orders.')
    if data.opportunity_id:
        from app.crm.models import Opportunity
        opportunity = company_record(db, Opportunity, data.opportunity_id, user.company_id)
        if opportunity.customer_id != subject.id or opportunity.executive_id != executive_id or opportunity.stage == 'lost':
            fail(422, 'opportunity_mismatch', 'Link an active opportunity for this customer and executive. Convert prospect opportunities to a customer first.')
    channel = 'ecommerce' if data.source == 'ecommerce' else 'crm' if data.source == 'crm' else 'sales'
    priced = calculate_basket(db, BasketInput(customer_id=subject.id, channel=channel, lines=data.lines), user)
    if not priced.minimum_order_met: fail(422, 'minimum_order_not_met', 'The basket does not meet the company minimum order.')
    term_id = data.payment_term_id or subject.payment_term_id
    if not term_id: fail(422, 'payment_terms_required', 'Select active payment terms on the customer or document.')
    term = company_record(db, master.PaymentTerm, term_id, user.company_id)
    if not term.is_active: fail(422, 'inactive_payment_terms', 'Choose active payment terms.')
    settings = db.get(CompanySettings, user.company_id)
    address = subject.billing_address or {}
    selected_address = None
    if data.delivery_address_id:
        selected_address = db.scalar(select(master.CustomerAddress).where(master.CustomerAddress.id == data.delivery_address_id,
            master.CustomerAddress.customer_id == subject.id, master.CustomerAddress.is_active))
        if not selected_address: fail(422, 'invalid_delivery_address', 'Choose an active address belonging to this customer.')
        address = selected_address.address
    if data.delivery_method == 'delivery' and not str(address.get('line1', '')).strip():
        fail(422, 'delivery_address_required', 'Complete the customer billing/delivery address before ordering delivery.')
    if data.delivery_date and data.delivery_date < today(db, user): fail(422, 'past_delivery_date', 'Choose today or a future requested delivery date.')
    if data.delivery_method == 'pickup' and (data.delivery_charge or data.delivery_tax_code_id or data.delivery_address_id):
        fail(422, 'pickup_delivery_charge', 'Pickup must have zero delivery charge and no delivery tax code/address override.')
    if priced.free_delivery_eligible and data.delivery_charge:
        fail(422, 'free_delivery_applies', 'This basket qualifies for free delivery; use zero delivery charge.')
    tax_rate, tax_id = D(0), None
    if data.delivery_tax_code_id:
        tax = company_record(db, master.TaxCode, data.delivery_tax_code_id, user.company_id)
        if not tax.is_active: fail(422, 'inactive_tax_code', 'Choose an active delivery tax code.')
        tax_id = tax.id
        if settings.gst_enabled and subject.tax_status not in ('exempt', 'export'): tax_rate = tax.gst_rate
    elif data.delivery_charge and settings.gst_enabled and subject.tax_status not in ('exempt', 'export'):
        fail(422, 'delivery_tax_code_required', 'Select a shared tax code for the delivery charge.')
    delivery_tax = round_to(data.delivery_charge * tax_rate / 100, settings.tax_rounding_places)
    charge = round_to(data.delivery_charge, settings.tax_rounding_places)
    if charge != data.delivery_charge:
        fail(422, 'delivery_charge_precision', 'Use the company’s monetary rounding precision for delivery charges.')
    total = priced.total_before_delivery + charge + delivery_tax
    if total > D('999999999999'): fail(422, 'document_amount_limit', 'The document total exceeds the supported commercial amount limit.')
    expiry = valid_until or priced.quote_valid_until
    if expiry < today(db, user) or expiry > priced.quote_valid_until:
        fail(422, 'quote_validity', f'Validity must be from today through {priced.quote_valid_until}.')
    reasons = list(priced.approval_reasons)
    if subject.payment_term_id != term.id: reasons.append('payment_terms_override')
    company = db.get(Company, user.company_id)
    snap = s.DocumentSnapshot(customer={'id': str(subject.id), 'code': subject.code, 'name': subject.name, 'legal_name': subject.legal_name,
        'gstin': subject.gstin, 'billing_address': subject.billing_address, 'version': subject.version},
        company={'name': settings.legal_name or company.name, 'address': settings.address, 'gstin': settings.gstin, 'version': settings.version},
        terms=s.TermsSnapshot(id=term.id, code=term.code, name=term.name, days=term.days, version=term.version),
        delivery=s.DeliverySnapshot(method=data.delivery_method, address_id=selected_address.id if selected_address else None,
            address=s.Address(**address), requested_date=data.delivery_date, charge=charge, tax_code_id=tax_id, tax_rate=tax_rate,
            tax_amount=delivery_tax, total=charge+delivery_tax), pricing=priced, total_amount=total, currency=priced.currency,
        approval_required=bool(reasons), approval_reasons=sorted(set(reasons)), valid_until=expiry, calculated_at=utcnow())
    return snap, executive_id


def commercial_fingerprint(snapshot):
    ignored = {'calculated_at', 'pricing_date', 'quote_valid_until', 'valid_until', 'customer_version'}
    decimals = {'quantity', 'base_quantity', 'unit_price_before', 'unit_price_after', 'discount_percent', 'base_unit_price',
                'final_unit_price', 'gross_amount', 'discount_amount', 'net_amount', 'tax_rate', 'tax_amount', 'line_total',
                'cost_amount', 'margin_amount', 'margin_percent', 'minimum_margin', 'total_before_delivery', 'minimum_order',
                'free_delivery_threshold', 'charge', 'total', 'total_amount'}
    def prune(value):
        if isinstance(value, dict):
            return {key: format(D(str(val)).normalize(), 'f') if key in decimals and val is not None else prune(val)
                    for key, val in value.items() if key not in ignored and not (key == 'version' and 'legal_name' in value)}
        if isinstance(value, list): return [prune(val) for val in value]
        return value
    return digest(prune(encode(snapshot)))

def assert_live(db, values, snapshot, expected_fingerprint, user, quoted=False, customer_checkout=False):
    if quoted and date_expired(db, snapshot['valid_until'], user): fail(409, 'quotation_expired', 'This quotation has expired. Create a new revision.')
    data = s.DocumentData(**{key: val for key, val in values.items() if key in s.DocumentData.model_fields})
    # Check live rules without extending the saved offer validity.
    current, _ = build_snapshot(db, data, user, customer_checkout=customer_checkout)
    if commercial_fingerprint(current) != expected_fingerprint:
        fail(409, 'repricing_required', 'Prices, tax, terms or commercial rules changed. Save a new revision/draft and review the current prices before proceeding.')
    return current

def date_expired(db, value, user):
    from datetime import date
    return date.fromisoformat(value) < today(db, user) if isinstance(value, str) else value < today(db, user)

def add_lines(db, model, parent_key, parent_id, snapshot, user):
    for index, line in enumerate(snapshot.pricing.lines, 1):
        product = company_record(db, master.Product, line.product_id, user.company_id)
        db.add(model(company_id=user.company_id, **{parent_key: parent_id}, line_number=index, product_id=line.product_id,
            uom_id=line.uom_id, base_uom_id=product.uom_id, quantity=line.quantity, base_quantity=line.base_quantity, snapshot=encode(line)))

def line_output(db, model, parent_key, ident, user):
    return [{'id': row.id, 'line_number': row.line_number, 'product_id': row.product_id, 'uom_id': row.uom_id,
             'base_uom_id': row.base_uom_id, 'quantity': row.quantity, 'base_quantity': row.base_quantity, 'pricing': row.snapshot}
            for row in db.scalars(select(model).where(model.company_id == user.company_id, getattr(model, parent_key) == ident).order_by(model.line_number))]



