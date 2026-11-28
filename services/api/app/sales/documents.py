from app.approvals.service import bridge as approval_bridge
from uuid import UUID
from datetime import timedelta
from sqlalchemy import delete, select
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters.service import allocate_number, check_version, company_record
from . import common as c, credit, models as m, schemas as s


def current_revision(db, quote, user):
    return db.scalars(select(m.QuotationRevision).where(m.QuotationRevision.company_id == user.company_id,
        m.QuotationRevision.quotation_id == quote.id, m.QuotationRevision.revision_number == quote.current_revision)).one()


def quote_output(db, item, user, revision=None):
    revision = revision or current_revision(db, item, user)
    converted = db.scalar(select(m.SalesOrder.id).where(m.SalesOrder.company_id == user.company_id, m.SalesOrder.quotation_id == item.id))
    return c.encode({'id': item.id, 'code': item.code, 'status': item.status, 'version': item.version, 'customer_id': item.customer_id,
        'executive_id': item.executive_id, 'created_by': item.created_by, 'customer_name': revision.snapshot['customer']['name'],
        'executive_name': company_record(db, User, item.executive_id, user.company_id).full_name,
        'current_revision': revision.revision_number, 'revision_id': revision.id, 'values': {**revision.input_data, 'version': item.version},
        'snapshot': revision.snapshot, 'lines': c.line_output(db, m.QuotationLine, 'revision_id', revision.id, user),
        'history': c.history(db, user, item), 'converted_order_id': converted, 'created_at': item.created_at, 'updated_at': item.updated_at})


def order_output(db, item, user):
    result = credit.evaluate(db, item, user) if item.status not in ('draft', 'cancelled') else None
    return c.encode({'id': item.id, 'code': item.code, 'status': item.status, 'version': item.version, 'customer_id': item.customer_id,
        'executive_id': item.executive_id, 'created_by': item.created_by, 'customer_name': item.snapshot['customer']['name'],
        'executive_name': company_record(db, User, item.executive_id, user.company_id).full_name, 'source': item.source,
        'source_reference': item.source_reference, 'quotation_id': item.quotation_id, 'quote_revision_id': item.quote_revision_id,
        'repeat_of_id': item.repeat_of_id, 'commercial_status': item.commercial_status, 'credit_status': item.credit_status,
        'current_credit': result, 'credit_override_valid': credit.override_valid(item, result) if result else False,
        'values': {**item.input_data, 'source_reference': item.source_reference, 'version': item.version}, 'snapshot': item.snapshot,
        'lines': c.line_output(db, m.OrderLine, 'order_id', item.id, user), 'history': c.history(db, user, item),
        'allowed_next_status': c.NEXT.get(item.status), 'confirmed_at': item.confirmed_at,
        'created_at': item.created_at, 'updated_at': item.updated_at})


def save_quote(db, data, user, ident=None):
    item = c.document(db, m.Quotation, ident, user) if ident else None
    if item:
        check_version(item, data.version)
        if item.status in ('converted', 'cancelled'): fail(409, 'quotation_locked', 'Converted/cancelled quotations cannot be revised.')
        if item.customer_id != data.customer_id: fail(422, 'customer_immutable', 'Create a new quotation to change its customer.')
        if not data.revision_note: fail(422, 'revision_note_required', 'Describe the quotation revision.')
    snapshot, executive = c.build_snapshot(db, data, user, data.valid_until)
    if item:
        item.current_revision += 1; item.version += 1; item.status = 'draft'; item.executive_id = executive; item.opportunity_id = data.opportunity_id
    else:
        code = allocate_code(db, m.Quotation, 'QUOTATION', user)
        item = m.Quotation(company_id=user.company_id, code=code, customer_id=data.customer_id, executive_id=executive,
            created_by=user.id, opportunity_id=data.opportunity_id)
        db.add(item); db.flush()
    values = data.model_dump(mode='json', exclude={'command_id', 'version', 'revision_note'})
    values.update(executive_id=str(executive), payment_term_id=str(snapshot.terms.id), valid_until=snapshot.valid_until.isoformat())
    revision = m.QuotationRevision(company_id=user.company_id, quotation_id=item.id, revision_number=item.current_revision,
        created_by=user.id, input_data=values, snapshot=c.encode(snapshot), fingerprint=c.commercial_fingerprint(snapshot),
        valid_until=snapshot.valid_until, revision_note=data.revision_note)
    db.add(revision); db.flush(); c.add_lines(db, m.QuotationLine, 'revision_id', revision.id, snapshot, user)
    c.event(db, user, 'quotation.revised' if ident else 'quotation.created', quote=item, revision=revision,
            note=data.revision_note, details={'revision': revision.revision_number, 'total': snapshot.total_amount})
    db.flush()
    return quote_output(db, item, user)


def submit_quote(db, item, data, user):
    check_version(item, data.version)
    if item.status not in ('draft', 'rejected'): fail(409, 'quotation_transition', 'Only a draft/rejected quotation can be submitted.')
    revision = current_revision(db, item, user)
    c.assert_live(db, revision.input_data, revision.snapshot, revision.fingerprint, user, quoted=True)
    item.status = 'pending_approval' if revision.snapshot['approval_required'] else 'approved'
    item.version += 1
    c.event(db, user, 'quotation.submitted', quote=item, revision=revision, note=data.note,
            details={'approval_required': revision.snapshot['approval_required'], 'reasons': revision.snapshot['approval_reasons'], 'status': item.status})
    db.flush(); return quote_output(db, item, user)


@approval_bridge('quotation')
def approve_quote(db, item, data, user):
    check_version(item, data.version)
    if item.status != 'pending_approval': fail(409, 'quotation_transition', 'Only a pending quotation can be reviewed.')
    if user.id in (item.created_by, item.executive_id): fail(403, 'self_approval', 'Another authorized manager must review this quotation.')
    if not data.note: fail(422, 'approval_reason_required', 'Record the approval/rejection reason.')
    revision = current_revision(db, item, user)
    if data.decision == 'approve': c.assert_live(db, revision.input_data, revision.snapshot, revision.fingerprint, user, quoted=True)
    item.status = 'approved' if data.decision == 'approve' else 'rejected'; item.version += 1
    c.event(db, user, 'quotation.'+data.decision, quote=item, revision=revision, note=data.note,
            details={'fingerprint': revision.fingerprint, 'revision': revision.revision_number})
    db.flush(); return quote_output(db, item, user)


def create_order(db, data, user, ident=None, quote=None, revision=None, repeat_of=None, customer_checkout=False):
    item = c.document(db, m.SalesOrder, ident, user) if ident else None
    if item:
        check_version(item, data.version)
        if item.status != 'draft' or item.quotation_id: fail(409, 'order_locked', 'Only an unconfirmed direct order can be edited. Quoted orders retain their approved revision.')
        if item.customer_id != data.customer_id: fail(422, 'customer_immutable', 'Create a new order to change its customer.')
        if data.source != item.input_data['source'] or data.source_reference != item.source_reference:
            fail(422, 'source_immutable', 'Order source and external reference cannot change.')
    if not item and data.source_reference:
        duplicate = db.scalar(select(m.SalesOrder.id).where(m.SalesOrder.company_id == user.company_id,
            m.SalesOrder.source == data.source, m.SalesOrder.source_reference == data.source_reference))
        if duplicate: fail(409, 'duplicate_source_reference', 'This channel order reference already has a Sales Order.')
    if quote:
        snapshot = s.DocumentSnapshot(**revision.snapshot); executive = quote.executive_id
    else: snapshot, executive = c.build_snapshot(db, data, user, customer_checkout=customer_checkout)
    values = data.model_dump(mode='json', exclude={'command_id', 'version', 'source_reference'})
    values.update(executive_id=str(executive), payment_term_id=str(snapshot.terms.id))
    if item:
        db.execute(delete(m.OrderLine).where(m.OrderLine.order_id == item.id, m.OrderLine.company_id == user.company_id))
        item.version += 1; item.executive_id = executive; item.opportunity_id = data.opportunity_id
    else:
        code = allocate_code(db, m.SalesOrder, 'SO', user)
        item = m.SalesOrder(company_id=user.company_id, code=code, customer_id=data.customer_id, executive_id=executive,
            created_by=user.id, opportunity_id=data.opportunity_id, source='repeat' if repeat_of else data.source,
            source_reference=data.source_reference, quotation_id=quote.id if quote else None,
            quote_revision_id=revision.id if revision else None, repeat_of_id=repeat_of.id if repeat_of else None)
        db.add(item)
    item.input_data = values; item.snapshot = c.encode(snapshot); item.fingerprint = c.commercial_fingerprint(snapshot)
    item.total_amount = snapshot.total_amount; item.currency = snapshot.currency
    item.commercial_status = 'approved' if quote else 'not_submitted'
    db.flush(); c.add_lines(db, m.OrderLine, 'order_id', item.id, snapshot, user)
    c.event(db, user, 'order.edited' if ident else 'order.created', order=item, note=data.notes,
            details={'source': item.source, 'quotation': quote.code if quote else None, 'repeat_of': repeat_of.code if repeat_of else None})
    db.flush(); return order_output(db, item, user)


def convert_quote(db, quote, data, user):
    check_version(quote, data.version)
    if quote.status != 'approved': fail(409, 'quotation_not_approved', 'Approve the current quotation revision before conversion.')
    if db.scalar(select(m.SalesOrder.id).where(m.SalesOrder.company_id == user.company_id, m.SalesOrder.quotation_id == quote.id)):
        fail(409, 'quotation_already_converted', 'This quotation already has a Sales Order.')
    revision = current_revision(db, quote, user)
    c.assert_live(db, revision.input_data, revision.snapshot, revision.fingerprint, user, quoted=True)
    body = {k: v for k, v in revision.input_data.items() if k in s.DocumentData.model_fields}
    order = create_order(db, s.OrderInput(**body, command_id=data.command_id), user, quote=quote, revision=revision)
    created = db.get(m.SalesOrder, UUID(order['id']))
    order = confirm_order(db, created, s.VersionCommand(command_id=data.command_id, version=created.version, note=f'Accepted quotation {quote.code}'), user)
    quote.status = 'converted'; quote.version += 1
    c.event(db, user, 'quotation.converted', quote=quote, revision=revision, note=data.note, details={'order_id': order['id'], 'order_code': order['code']})
    db.flush(); return order


def live_order(db, item, user, customer_checkout=False):
    c.assert_live(db, item.input_data, item.snapshot, item.fingerprint, user, quoted=bool(item.quotation_id), customer_checkout=customer_checkout)


def submit_order(db, item, data, user, customer_checkout=False):
    check_version(item, data.version)
    if item.status != 'draft' or item.quotation_id: fail(409, 'order_transition', 'Submit an unconfirmed direct order for commercial review.')
    if item.commercial_status == 'pending': fail(409, 'order_transition', 'This order is already awaiting review.')
    live_order(db, item, user, customer_checkout=customer_checkout)
    item.commercial_status = 'pending' if item.snapshot['approval_required'] else 'approved'; item.version += 1
    c.event(db, user, 'order.commercial_submitted', order=item, note=data.note,
        details={'status': item.commercial_status, 'reasons': item.snapshot['approval_reasons']})
    db.flush(); return order_output(db, item, user)


@approval_bridge('commercial')
def approve_order(db, item, data, user):
    check_version(item, data.version)
    if item.status != 'draft' or item.commercial_status != 'pending': fail(409, 'order_transition', 'Only an order pending commercial approval can be reviewed.')
    if user.id in (item.created_by, item.executive_id): fail(403, 'self_approval', 'Another manager must review this order.')
    if not data.note: fail(422, 'approval_reason_required', 'Record the approval/rejection reason.')
    if data.decision == 'approve': live_order(db, item, user)
    item.commercial_status = 'approved' if data.decision == 'approve' else 'rejected'; item.version += 1
    c.event(db, user, 'order.commercial_'+data.decision, order=item, note=data.note, details={'fingerprint': item.fingerprint})
    db.flush(); return order_output(db, item, user)


def confirm_order(db, item, data, user, customer_checkout=False):
    check_version(item, data.version)
    if item.status != 'draft': fail(409, 'order_transition', 'Only a draft order can be confirmed.')
    live_order(db, item, user, customer_checkout=customer_checkout)
    if item.snapshot['approval_required'] and item.commercial_status != 'approved':
        fail(409, 'commercial_approval_required', 'Approve the current margin/discount/terms exception first.')
    if item.commercial_status == 'rejected': fail(409, 'commercial_rejected', 'Revise and resubmit the rejected order.')
    item.commercial_status = 'approved'; item.status = 'confirmed'; item.confirmed_at = utcnow(); item.version += 1
    result = credit.evaluate(db, item, user); item.credit_status = 'hold' if result.hold else 'clear'; item.credit_snapshot = c.encode(result)
    from .repeat import on_confirmation
    on_confirmation(db, item, user)
    c.event(db, user, 'order.confirmed', order=item, note=data.note,
        details={'central_demand_document': True, 'credit_status': item.credit_status, 'credit': c.encode(result)})
    db.flush(); return order_output(db, item, user)


def release_credit(db, item, data, user):
    check_version(item, data.version)
    if item.status not in ('confirmed', 'credit_approved'): fail(409, 'order_transition', 'Release credit before warehouse processing.')
    result = credit.evaluate(db, item, user); item.credit_snapshot = c.encode(result); item.version += 1
    if result.hold and not credit.override_valid(item, result): item.credit_status = 'hold'
    else: item.credit_status = 'override' if result.hold else 'clear'; item.status = 'credit_approved'
    if item.status == 'credit_approved':
        from .repeat import on_release
        on_release(db, item, user)
    c.event(db, user, 'order.credit_checked', order=item, note=data.note, details={'credit': c.encode(result), 'status': item.status})
    db.flush(); return order_output(db, item, user)


@approval_bridge('credit')
def approve_credit(db, item, data, user):
    check_version(item, data.version)
    if item.status not in ('confirmed', 'credit_approved', 'allocated', 'picking', 'packed'):
        fail(409, 'order_transition', 'Credit exceptions are reviewed before dispatch.')
    if user.id in (item.created_by, item.executive_id): fail(403, 'self_approval', 'Another authorized finance approver must review this credit exception.')
    if not data.note: fail(422, 'credit_reason_required', 'Record why this exact credit exposure is approved.')
    result = credit.evaluate(db, item, user)
    if 'customer_blocked' in result.reasons: fail(409, 'customer_blocked', 'Unblock the customer in Master Data before approving credit.')
    item.credit_override_hash = result.fingerprint; item.credit_override_until = utcnow()+timedelta(hours=credit.OVERRIDE_HOURS)
    item.credit_status = 'override' if result.hold else 'clear'; item.credit_snapshot = c.encode(result)
    if item.status == 'confirmed': item.status = 'credit_approved'
    item.version += 1
    from .repeat import on_release
    on_release(db, item, user)
    c.event(db, user, 'order.credit_exception_approved', order=item, note=data.note,
        details={'credit': c.encode(result), 'expires_at': item.credit_override_until})
    db.flush(); return order_output(db, item, user)


def handoff(db, item, data, user):
    from app.logistics.models import Delivery
    if db.scalar(select(Delivery.id).where(Delivery.order_id==item.id,Delivery.company_id==user.company_id,Delivery.status!='cancelled')):
        fail(409,'logistics_pod_required','This order is managed by Logistics. Use its run and verified POD workflow.')
    check_version(item, data.version)
    expected = c.NEXT.get(item.status)
    if data.to_status != expected: fail(409, 'invalid_order_transition', f'Current state {item.status} cannot move to {data.to_status}.')
    permission = 'sales.dispatch' if data.to_status == 'dispatched' else 'sales.deliver' if data.to_status == 'delivered' else 'sales.fulfilment'
    if not c.permitted(user, permission): fail(403, 'permission_denied', 'Your role cannot record this fulfilment handoff.')
    if data.to_status in ('allocated', 'dispatched'): credit.gate(db, item, user)
    rows = list(db.scalars(select(m.OrderLine).where(m.OrderLine.company_id == user.company_id, m.OrderLine.order_id == item.id)))
    supplied = {row.order_line_id: row.quantity for row in data.lines}
    if len(supplied) != len(data.lines) or len(supplied) != len(rows) or any(supplied.get(row.id) != row.quantity for row in rows):
        fail(422, 'handoff_quantities', 'A full-order stage requires every order line exactly once at its ordered quantity. Partial fulfilment belongs to the warehouse workflow.')
    if data.to_status in ('allocated','picking','packed','dispatched'):
        fail(409,'wms_required','Use Warehouse reservation, picking, packing and dispatch. Each stock movement must post to the inventory ledger.')
    item.status = data.to_status; item.version += 1
    if item.status == 'delivered': item.delivered_at = utcnow()
    c.event(db, user, 'order.'+item.status, order=item, note=data.note, reference=data.evidence_reference,
        details={'source': 'manual_evidenced_handoff', 'inventory_posted': False, 'lines': data.model_dump(mode='json')['lines']})
    db.flush(); return order_output(db, item, user)


def close_order(db, item, data, user):
    check_version(item, data.version)
    if item.status != 'delivered': fail(409, 'order_transition', 'Only a delivered order can be closed.')
    if credit.coverage(db, item.id, user) < item.total_amount:
        fail(409, 'financial_reconciliation_required', 'Finance must account for the full order in a verified position before closure. Closing cannot erase unbilled exposure.')
    if not data.note: fail(422, 'closure_note_required', 'Record the closure/reconciliation note.')
    item.status = 'closed'; item.closed_at = utcnow(); item.version += 1
    c.event(db, user, 'order.closed', order=item, note=data.note); db.flush()
    return order_output(db, item, user)


def cancel_order(db, item, data, user, customer_checkout=False):
    check_version(item, data.version)
    if customer_checkout:
        from app.commerce.service import identity
        _,customer,_=identity(db,user)
        if item.customer_id!=customer.id or item.source!='ecommerce' or item.status not in ('draft','confirmed','credit_approved'):fail(403,'customer_order_scope','Only your own undispatched storefront order can be cancelled here.')
    if not data.note: fail(422, 'cancellation_reason_required', 'Record the cancellation reason.')
    if item.status in ('dispatched', 'delivered', 'closed', 'cancelled'): fail(409, 'order_transition', 'A dispatched/delivered/closed order needs the return or finance workflow.')
    if item.status != 'draft' and not customer_checkout and not c.permitted(user, 'sales.manage'): fail(403, 'permission_denied', 'A sales manager must cancel a confirmed order.')
    if credit.coverage(db, item.id, user) > 0: fail(409, 'finance_reversal_required', 'Reverse the accounted finance exposure before cancellation.')
    if item.status in ('allocated', 'picking', 'packed') and (not c.permitted(user, 'sales.fulfilment') or not data.release_reference):
        fail(422, 'release_evidence_required', 'A warehouse-authorized cancellation needs the actual allocation/stock-release reference.')
    from app.wms.service import release_order
    release_order(db,item,data,user)
    item.status = 'cancelled'; item.cancelled_at = utcnow(); item.version += 1
    c.event(db, user, 'order.cancelled', order=item, note=data.note, reference=data.release_reference)
    db.flush(); return order_output(db, item, user)


def repeat_order(db, item, data, user):
    if item.status in ('draft', 'cancelled'): fail(409, 'order_not_repeatable', 'Repeat a non-cancelled confirmed order.')
    values = {key: val for key, val in item.input_data.items() if key in s.DocumentData.model_fields}
    values.update(source='manual', executive_id=None, opportunity_id=None, delivery_date=data.delivery_date,
                  notes=f'Repeat of {item.code}', customer_reference='')
    return create_order(db, s.OrderInput(**values, command_id=data.command_id), user, repeat_of=item)





def allocate_code(db, model, doc_type, user):
    for _ in range(100):
        code = allocate_number(db, user.company_id, doc_type)
        if not db.scalar(select(model.id).where(model.company_id == user.company_id, model.code == code)):
            return code
    fail(409, 'sequence_collision', 'Adjust the document numbering sequence to avoid existing numbers.')


def cancel_quote(db, item, data, user):
    check_version(item, data.version)
    if item.status in ('converted', 'cancelled'): fail(409, 'quotation_locked', 'This quotation is already converted or cancelled.')
    if not data.note: fail(422, 'cancellation_reason_required', 'Record the cancellation reason.')
    item.status = 'cancelled'; item.version += 1
    c.event(db, user, 'quotation.cancelled', quote=item, note=data.note); db.flush()
    return quote_output(db, item, user)


