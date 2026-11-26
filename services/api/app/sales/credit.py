from zoneinfo import ZoneInfo
from decimal import Decimal
from sqlalchemy import select
from app.core.security import fail
from app.admin.models import CompanySettings
from app.db.models import utcnow
from app.masters import models as master
from app.masters.service import audit, check_version, company_record
from . import common as c, models as m, schemas as s

D = Decimal
MAX_POSITION_AGE_DAYS = 1
OVERRIDE_HOURS = 8


def coverage(db, order_id, user):
    from app.finance import models as fm
    from sqlalchemy import func
    active=db.get(fm.Control,user.company_id)
    if active:
        legacy=D(active.legacy_coverage.get(str(order_id),0))
        invoices=db.scalar(select(func.coalesce(func.sum(fm.Document.amount),0)).where(fm.Document.company_id==user.company_id,fm.Document.kind=='customer_invoice',fm.Document.data['order_id'].astext==str(order_id),fm.Document.status=='posted'))
        return legacy+invoices
    return db.scalar(select(m.CreditCoverage.accounted_amount).where(m.CreditCoverage.company_id == user.company_id, m.CreditCoverage.order_id == order_id)) or D(0)


def evaluate(db, order, user):
    subject = company_record(db, master.Customer, order.customer_id, user.company_id)
    settings = db.get(CompanySettings, user.company_id)
    currency = settings.currency
    day = c.today(db, user)
    position = db.scalar(select(m.CreditPosition).where(m.CreditPosition.company_id == user.company_id, m.CreditPosition.customer_id == subject.id))
    others = list(db.scalars(select(m.SalesOrder).where(m.SalesOrder.company_id == user.company_id,
        m.SalesOrder.customer_id == subject.id, m.SalesOrder.id != order.id, m.SalesOrder.status.notin_(['draft', 'cancelled']))))
    entries = [{'id': str(row.id), 'total': str(row.total_amount), 'accounted': str(coverage(db, row.id, user)), 'currency': row.currency} for row in others]
    other_exposure = sum((max(D(0), row.total_amount - coverage(db, row.id, user)) for row in others if row.currency == currency), D(0))
    proposed = max(D(0), order.total_amount - coverage(db, order.id, user))
    reasons = []
    if not subject.is_active or subject.status == 'blocked': reasons.append('customer_blocked')
    known = bool(position and position.currency == currency)
    outstanding, overdue = (position.outstanding, position.overdue) if known else (None, None)
    if not position: reasons.append('credit_position_missing')
    elif position.currency != currency: reasons.append('credit_currency_mismatch')
    elif (day - position.as_of_date).days > MAX_POSITION_AGE_DAYS: reasons.append('credit_position_stale')
    from app.finance import models as fm
    if db.get(fm.Control,user.company_id):
        from app.finance.reports import customer_position
        from types import SimpleNamespace
        live=customer_position(db,user,subject.id)
        position=SimpleNamespace(id=None,version=c.digest(live),**live,currency=currency)
        outstanding,overdue=live['outstanding'],live['overdue'];known=True
        reasons=[reason for reason in reasons if reason not in ('credit_position_missing','credit_currency_mismatch','credit_position_stale')]
    if any(row.currency != currency and row.total_amount > coverage(db, row.id, user) for row in others) or order.currency != currency:
        reasons.append('order_currency_mismatch'); known = False
    total = outstanding + other_exposure + proposed if known else None
    if overdue is not None and overdue > 0: reasons.append('overdue_receivables')
    if total is not None and total > subject.credit_limit: reasons.append('credit_limit_exceeded')
    fingerprint_input = {'customer_id': subject.id, 'customer_version': subject.version, 'limit': subject.credit_limit,
        'position_id': position.id if position else None, 'position_version': position.version if position else None,
        'orders': sorted(entries, key=lambda x: x['id']), 'order_id': order.id, 'proposed': proposed,
        'currency': currency, 'day': day, 'reasons': reasons}
    fingerprint=c.digest(fingerprint_input)
    result=s.CreditResult(customer_id=subject.id, currency=currency, credit_limit=subject.credit_limit, outstanding=outstanding,
        overdue=overdue, other_order_exposure=other_exposure, proposed_order_amount=proposed, total_exposure=total,
        available_credit=subject.credit_limit-total if total is not None else None, position_as_of=position.as_of_date if position else None,
        position_reference=position.source_reference if position else None, hold=bool(reasons), reasons=reasons,
        fingerprint=fingerprint, evaluated_at=utcnow())
    # PostgreSQL restores fixed-scale NUMERICs. Scale is not a business change.
    # Keep the exact same dependency IDs/versions without changing existing override hashes.
    number=lambda value:format(D(value).normalize(),'f')
    result._approval_fingerprint=c.digest({**fingerprint_input,'limit':number(subject.credit_limit),'proposed':number(proposed),
        'orders':[{**entry,'total':number(entry['total']),'accounted':number(entry['accounted'])} for entry in fingerprint_input['orders']]})
    return result


def override_valid(order, result):
    return bool(order.credit_override_hash and order.credit_override_hash == result.fingerprint and
                order.credit_override_until and order.credit_override_until > utcnow())


def gate(db, order, user):
    result = evaluate(db, order, user)
    if result.hold and not override_valid(order, result):
        fail(409, 'credit_hold', 'Credit is on hold or its approval expired. Request a fresh finance approval before allocation/dispatch.')
    return result


def position_output(db, item, user):
    subject = company_record(db, master.Customer, item.customer_id, user.company_id)
    rows = list(db.scalars(select(m.CreditCoverage).where(m.CreditCoverage.company_id == user.company_id, m.CreditCoverage.position_id == item.id)))
    return {'id': item.id, 'version': item.version, 'customer_id': item.customer_id, 'customer_name': subject.name,
        'as_of_date': item.as_of_date, 'currency': item.currency, 'outstanding': item.outstanding, 'overdue': item.overdue,
        'source_reference': item.source_reference, 'notes': item.notes, 'verified_by': item.verified_by, 'verified_at': item.verified_at,
        'covered_orders': [{'order_id': r.order_id, 'accounted_amount': r.accounted_amount, 'source_reference': r.source_reference} for r in rows],
        'source_type': 'finance_verified_position', 'invoice_or_receipt_posted': False}


def save_position(db, data, user, request_id):
    from app.finance.models import Control
    if db.get(Control,user.company_id):fail(409,'finance_ledger_active','Finance is active. Customer balances are calculated from invoices, receipts, notes and refunds; manual snapshots are locked.')
    subject = c.customer(db, data.customer_id, user, active=False)
    day = c.today(db, user)
    currency = db.get(CompanySettings, user.company_id).currency
    if data.as_of_date > day: fail(422, 'future_credit_position', 'Credit positions cannot be dated in the future.')
    item = db.scalar(select(m.CreditPosition).where(m.CreditPosition.company_id == user.company_id, m.CreditPosition.customer_id == subject.id))
    before = position_output(db, item, user) if item else None
    if item:
        check_version(item, data.version)
        if data.as_of_date < item.as_of_date: fail(409, 'credit_position_date', 'A verified credit position cannot move backwards in time.')
        item.version += 1
    elif data.version is not None: fail(409, 'edit_conflict', 'Reload this customer’s credit position.')
    else:
        item = m.CreditPosition(company_id=user.company_id, customer_id=subject.id, verified_by=user.id)
        db.add(item)
    item.currency = currency
    for key in ('as_of_date', 'outstanding', 'overdue', 'source_reference', 'notes'): setattr(item, key, getattr(data, key))
    item.verified_by = user.id; item.verified_at = utcnow(); db.flush()
    for covered in data.covered_orders:
        order = c.document(db, m.SalesOrder, covered.order_id, user)
        if order.customer_id != subject.id or order.status in ('draft', 'cancelled') or order.currency != item.currency:
            fail(422, 'credit_coverage_order', 'Accounted orders must be confirmed, in this customer/currency, and not cancelled.')
        if order.confirmed_at.astimezone(ZoneInfo(db.get(CompanySettings, user.company_id).timezone)).date() > data.as_of_date:
            fail(422, 'credit_coverage_date', 'The credit position cannot account for a later order.')
        if covered.accounted_amount > order.total_amount: fail(422, 'credit_coverage_amount', 'Accounted amount cannot exceed the order total.')
        row = db.scalar(select(m.CreditCoverage).where(m.CreditCoverage.company_id == user.company_id, m.CreditCoverage.order_id == order.id))
        if row and covered.accounted_amount < row.accounted_amount:
            fail(409, 'credit_coverage_reversal', 'Accounted exposure cannot be reduced through an opening-position update. Use a finance reversal workflow.')
        if not row:
            row = m.CreditCoverage(company_id=user.company_id, position_id=item.id, order_id=order.id)
            db.add(row)
        row.accounted_amount = covered.accounted_amount; row.source_reference = data.source_reference
    db.flush()
    result = position_output(db, item, user)
    audit(db, user, request_id, 'sales.credit_position.verified', 'credit-position', item.id, before, result)
    return result


