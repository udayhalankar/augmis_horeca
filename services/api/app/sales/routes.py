import uuid
from decimal import Decimal
from datetime import date
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.masters.service import check_version, company_record
from . import common as c, credit, documents as d, models as m, repeat, schemas as s

router = APIRouter(prefix='/api/v1/sales', tags=['Quotations & sales orders'])
channel_router = APIRouter(prefix='/api/v1', tags=['Shared channel sales order ingestion'])
read = require_permission('sales.view')
write = require_permission('sales.write')

@router.get('/catalog')
def catalog(user: User = Depends(read)):
    result = []
    for key, title, schema, permission in [('quotations', 'Quotations', s.QuotationInput, 'sales.write'),
        ('orders', 'Sales orders', s.OrderInput, 'sales.write'), ('credit-positions', 'Verified credit positions', s.CreditPositionInput, 'sales.credit.manage'),
        ('repeat-profiles', 'Repeat-order profiles', s.RepeatProfileInput, 'sales.write')]:
        if key == 'credit-positions' and not c.permitted(user, 'sales.credit.view'): continue
        shape = schema.model_json_schema()
        for hidden in ('command_id', 'version'): shape['properties'].pop(hidden, None)
        if not c.permitted(user, 'sales.manage'): shape['properties'].pop('executive_id', None)
        if not c.permitted(user, 'commerce.view') and 'source' in shape['properties']: shape['properties']['source']['enum'] = ['manual', 'crm']
        result.append({'key': key, 'title': title, 'group': 'sales', 'schema': shape, 'can_manage': c.permitted(user, permission)})
    return result

@router.get('/overview')
def overview(user: User = Depends(read), db: Session = Depends(get_db)):
    orders = list(db.scalars(c.query(m.SalesOrder, user)))
    quotes = list(db.scalars(c.query(m.Quotation, user)))
    return {'today': c.today(db, user), 'orders': len(orders), 'quotations': len(quotes),
        'confirmed_demand': sum(row.status not in ('draft', 'cancelled', 'closed') for row in orders),
        'credit_holds': sum(row.status == 'confirmed' and row.credit_status == 'hold' for row in orders),
        'commercial_pending': sum(row.commercial_status == 'pending' for row in orders)+sum(row.status == 'pending_approval' for row in quotes)}

@router.get('/lookups/{resource}')
def lookups(resource: str, q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1), include: uuid.UUID | None = None, customer_id: uuid.UUID | None = None,
            user: User = Depends(read), db: Session = Depends(get_db)):
    if resource == 'addresses':
        if not customer_id: return []
        subject = c.customer(db, customer_id, user)
        return [{'id': row.id, 'name': row.label, 'code': str(row.address.get('line1', ''))[:80], 'is_active': row.is_active}
                for row in subject.delivery_addresses if (row.id == include if include else row.is_active)]
    if resource == 'customers':
        model = master.Customer
        statement = select(model).where(model.company_id == user.company_id)
        if not c.all_access(user): statement = statement.where(model.sales_executive_id == user.id)
        if not include: statement = statement.where(model.is_active, model.status == 'active')
        label, code = model.name, model.code
    elif resource == 'orders':
        model = m.SalesOrder; statement = c.query(model, user); label = model.code; code = model.code
        if not include: statement = statement.where(model.status.notin_(['draft', 'cancelled']))
    elif resource == 'opportunities':
        from app.crm.models import Opportunity
        model = Opportunity; statement = select(model).where(model.company_id == user.company_id, model.customer_id.is_not(None), model.stage != 'lost')
        if not c.all_access(user): statement = statement.where(model.executive_id == user.id)
        label = model.title; code = model.title
    else: fail(404, 'not_found', 'Unknown sales lookup.')
    statement = statement.where(model.id == include) if include else statement.where(or_(label.icontains(q, autoescape=True), code.icontains(q, autoescape=True)))
    return [{'id': row.id, 'name': getattr(row, 'name', None) or getattr(row, 'title', None) or row.code,
             'code': getattr(row, 'code', None) or str(row.id)[:8], 'is_active': getattr(row, 'is_active', True)}
            for row in db.scalars(statement.order_by(label, model.id).offset((page-1)*50).limit(50))]


def listing(db, model, user, q, page, page_size, status):
    statement = c.query(model, user).join(master.Customer, master.Customer.id == model.customer_id)
    if q: statement = statement.where(or_(model.code.icontains(q, autoescape=True), master.Customer.name.icontains(q, autoescape=True)))
    if status: statement = statement.where(model.status == status)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.scalars(statement.order_by(model.updated_at.desc(), model.id).offset((page-1)*page_size).limit(page_size))
    items = []
    for row in rows:
        if model == m.Quotation:
            revision = d.current_revision(db, row, user); snapshot = revision.snapshot
            extra = {'revision': row.current_revision, 'valid_until': revision.valid_until}
        else: snapshot = row.snapshot; extra = {'source': row.source, 'commercial_status': row.commercial_status, 'credit_status': row.credit_status}
        items.append({'id': row.id, 'code': row.code, 'customer_name': snapshot['customer']['name'], 'status': row.status,
            'version': row.version, 'total_amount': snapshot['total_amount'], 'currency': snapshot['currency'], 'updated_at': row.updated_at, **extra})
    return {'items': items, 'total': total, 'page': page, 'page_size': page_size}

@router.get('/quotations')
def quotations(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100),
               status: str | None = Query(default=None, max_length=30), user: User = Depends(read), db: Session = Depends(get_db)):
    return listing(db, m.Quotation, user, q, page, page_size, status)

@router.get('/orders')
def orders(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100),
           status: str | None = Query(default=None, max_length=30), user: User = Depends(read), db: Session = Depends(get_db)):
    return listing(db, m.SalesOrder, user, q, page, page_size, status)

@router.get('/quotations/{ident}', response_model=s.QuotationOutput)
def quotation(ident: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
    return d.quote_output(db, c.document(db, m.Quotation, ident, user), user)

@router.get('/orders/{ident}', response_model=s.OrderOutput)
def order(ident: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
    return d.order_output(db, c.document(db, m.SalesOrder, ident, user), user)

@router.get('/quotations/{ident}/revisions')
def revisions(ident: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
    item = c.document(db, m.Quotation, ident, user)
    return [{'id': r.id, 'revision_number': r.revision_number, 'note': r.revision_note, 'created_at': r.created_at,
        'total_amount': r.snapshot['total_amount'], 'valid_until': r.valid_until} for r in db.scalars(select(m.QuotationRevision).where(
            m.QuotationRevision.company_id == user.company_id, m.QuotationRevision.quotation_id == item.id).order_by(m.QuotationRevision.revision_number.desc()))]

@router.get('/quotations/{ident}/revisions/{revision_number}', response_model=s.QuotationOutput)
def revision(ident: uuid.UUID, revision_number: int, user: User = Depends(read), db: Session = Depends(get_db)):
    item = c.document(db, m.Quotation, ident, user)
    row = db.scalar(select(m.QuotationRevision).where(m.QuotationRevision.company_id == user.company_id,
        m.QuotationRevision.quotation_id == item.id, m.QuotationRevision.revision_number == revision_number))
    if not row: fail(404, 'revision_not_found', 'This quotation revision does not exist.')
    return d.quote_output(db, item, user, row)

@router.post('/quotations', response_model=s.QuotationOutput)
def create_quotation(data: s.QuotationInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'quotation.create', data, lambda: d.save_quote(db, data, user))

@router.put('/quotations/{ident}', response_model=s.QuotationOutput)
def update_quotation(ident: uuid.UUID, data: s.QuotationInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'quotation.{ident}.revise', data, lambda: d.save_quote(db, data, user, ident))

@router.post('/orders', response_model=s.OrderOutput)
def create_order(data: s.OrderInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'order.create', data, lambda: d.create_order(db, data, user))

@router.put('/orders/{ident}', response_model=s.OrderOutput)
def update_order(ident: uuid.UUID, data: s.OrderInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'order.{ident}.edit', data, lambda: d.create_order(db, data, user, ident))


def register_action(resource, action, schema, permission, callback, output):
    model = m.Quotation if resource == 'quotations' else m.SalesOrder
    def handler(ident: uuid.UUID, data, request: Request, user: User = Depends(require_permission(permission)), db: Session = Depends(get_db)):
        return c.command(db, user, request.state.request_id, f'{resource}.{ident}.{action}', data,
                         lambda: callback(db, c.document(db, model, ident, user), data, user))
    handler.__annotations__['data'] = schema
    router.add_api_route(f'/{resource}/{{ident}}/{action}', handler, methods=['POST'], response_model=output,
        operation_id=f'sales_{resource}_{action}'.replace('-', '_'))

register_action('quotations', 'cancel', s.VersionCommand, 'sales.write', d.cancel_quote, s.QuotationOutput)
register_action('quotations', 'submit', s.VersionCommand, 'sales.write', d.submit_quote, s.QuotationOutput)
register_action('quotations', 'review', s.ApprovalCommand, 'sales.approve', d.approve_quote, s.QuotationOutput)
register_action('quotations', 'convert', s.VersionCommand, 'sales.confirm', d.convert_quote, s.OrderOutput)
register_action('orders', 'submit', s.VersionCommand, 'sales.write', d.submit_order, s.OrderOutput)
register_action('orders', 'review', s.ApprovalCommand, 'sales.approve', d.approve_order, s.OrderOutput)
register_action('orders', 'confirm', s.VersionCommand, 'sales.confirm', d.confirm_order, s.OrderOutput)
register_action('orders', 'release-credit', s.VersionCommand, 'sales.confirm', d.release_credit, s.OrderOutput)
register_action('orders', 'approve-credit', s.VersionCommand, 'sales.credit.approve', d.approve_credit, s.OrderOutput)
register_action('orders', 'handoff', s.FulfilmentCommand, 'sales.view', d.handoff, s.OrderOutput)
register_action('orders', 'close', s.VersionCommand, 'sales.close', d.close_order, s.OrderOutput)
register_action('orders', 'cancel', s.CancelCommand, 'sales.write', d.cancel_order, s.OrderOutput)
register_action('orders', 'repeat', s.RepeatOrderCommand, 'sales.write', d.repeat_order, s.OrderOutput)

@router.get('/approvals')
def approvals(user: User = Depends(read), db: Session = Depends(get_db)):
    quotes = listing(db, m.Quotation, user, '', 1, 100, 'pending_approval')['items'] if c.permitted(user, 'sales.approve') else []
    orders = []
    for row in db.scalars(c.query(m.SalesOrder, user).where(m.SalesOrder.status.notin_(['cancelled', 'closed', 'dispatched', 'delivered']))):
        if (row.commercial_status == 'pending' and c.permitted(user, 'sales.approve')) or (row.status != 'draft' and c.permitted(user, 'sales.credit.approve') and credit.evaluate(db, row, user).hold):
            orders.append({'id': row.id, 'code': row.code, 'customer_name': row.snapshot['customer']['name'], 'status': row.status,
                'commercial_status': row.commercial_status, 'credit_status': row.credit_status, 'total_amount': row.total_amount, 'currency': row.currency})
    return c.encode({'quotations': quotes, 'orders': orders})

@router.get('/credit-positions')
def positions(user: User = Depends(require_permission('sales.credit.view')), db: Session = Depends(get_db)):
    statement = select(m.CreditPosition).join(master.Customer, master.Customer.id == m.CreditPosition.customer_id).where(m.CreditPosition.company_id == user.company_id)
    if not c.all_access(user): statement = statement.where(master.Customer.sales_executive_id == user.id)
    return c.encode([credit.position_output(db, row, user) for row in db.scalars(statement.order_by(master.Customer.name))])

@router.post('/credit-positions')
def save_position(data: s.CreditPositionInput, request: Request, user: User = Depends(require_permission('sales.credit.manage')), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'credit_position.verify', data, lambda: credit.save_position(db, data, user, request.state.request_id))

@router.get('/repeat-profiles')
def repeat_profiles(user: User = Depends(read), db: Session = Depends(get_db)):
    return [repeat.profile_output(db, row, user) for row in db.scalars(repeat.profile_query(user).order_by(m.RepeatProfile.created_at.desc()))]

@router.post('/repeat-profiles')
def save_profile(data: s.RepeatProfileInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'repeat_profile.create', data, lambda: repeat.save_profile(db, data, user))

@router.put('/repeat-profiles/{ident}')
def update_profile(ident: uuid.UUID, data: s.RepeatProfileInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'repeat_profile.{ident}.update', data, lambda: repeat.save_profile(db, data, user, ident))

@router.post('/repeat/generate')
def generate_reminders(data: s.SalesCommand, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'repeat.generate', data, lambda: repeat.generate(db, user.company_id, user))

@router.get('/repeat/reminders')
def reminders(user: User = Depends(read), db: Session = Depends(get_db)):
    statement = select(m.RepeatReminder).where(m.RepeatReminder.company_id == user.company_id)
    if not c.all_access(user): statement = statement.where(m.RepeatReminder.executive_id == user.id)
    result = []
    for row in db.scalars(statement.order_by(m.RepeatReminder.reminder_date.desc()).limit(200)):
        profile = db.get(m.RepeatProfile, row.profile_id)
        result.append({'id': row.id, 'version': row.version, 'customer_name': company_record(db, master.Customer, profile.customer_id, user.company_id).name,
            'product_name': company_record(db, master.Product, profile.product_id, user.company_id).name, 'status': row.status, 'work_plan_id': row.work_plan_id,
            'expected_reorder_date': row.expected_reorder_date, 'reminder_date': row.reminder_date, 'note': row.note})
    return c.encode(result)

@router.post('/repeat/reminders/{ident}/dismiss')
def dismiss_reminder(ident: uuid.UUID, data: s.ReminderCommand, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    def execute():
        row = company_record(db, m.RepeatReminder, ident, user.company_id)
        if not c.all_access(user) and row.executive_id != user.id: fail(404, 'not_found', 'This reminder is unavailable.')
        check_version(row, data.version)
        if row.status != 'pending': fail(409, 'reminder_transition', 'Only a pending reminder can be dismissed.')
        row.status = 'dismissed'; row.note = data.note; row.version += 1
        from app.crm.models import WorkPlan
        plan = company_record(db, WorkPlan, row.work_plan_id, user.company_id)
        if plan.status == 'planned': plan.status = 'cancelled'; plan.version += 1
        db.flush(); return {'id': row.id, 'version': row.version, 'status': row.status}
    return c.command(db, user, request.state.request_id, f'repeat_reminder.{ident}.dismiss', data, execute)

@router.get('/demand/{ident}')
def demand(ident: uuid.UUID, user: User = Depends(require_permission('sales.demand.view')), db: Session = Depends(get_db)):
    item = company_record(db, m.SalesOrder, ident, user.company_id)
    if item.status in ('draft', 'cancelled'): fail(409, 'not_demand', 'Only a confirmed, non-cancelled order is a demand document.')
    credit_check = credit.evaluate(db, item, user)
    lines = db.scalars(select(m.OrderLine).where(m.OrderLine.company_id == user.company_id, m.OrderLine.order_id == item.id).order_by(m.OrderLine.line_number))
    return c.encode({'id': item.id, 'code': item.code, 'status': item.status, 'version': item.version,
        'customer': item.snapshot['customer']['name'], 'delivery': {key: val for key, val in item.snapshot['delivery'].items() if key in ('method', 'address', 'requested_date')},
        'credit_released': item.status in ('credit_approved', 'allocated', 'picking', 'packed', 'dispatched', 'delivered', 'closed') and (not credit_check.hold or credit.override_valid(item, credit_check)),
        'requires_live_credit_check_before_allocation_dispatch': True,
        'lines': [{'id': line.id, 'product_id': line.product_id, 'product_code': line.snapshot['product_code'], 'product_name': line.snapshot['product_name'],
                   'quantity': line.quantity, 'uom_id': line.uom_id, 'base_quantity': line.base_quantity, 'base_uom_id': line.base_uom_id} for line in lines]})


def register_channel(prefix, permission, source):
    def receive(data: s.OrderInput, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
        if not c.permitted(user, permission): fail(403, 'permission_denied', 'Your role cannot create orders for this channel.')
        values = data.model_copy(update={'source': source})
        return c.command(db, user, request.state.request_id, f'{prefix}.orders.create', values, lambda: d.create_order(db, values, user))
    channel_router.add_api_route(f'/{prefix}/orders', receive, methods=['POST'], response_model=s.OrderOutput, name=f'{prefix}_create_sales_order')

register_channel('crm', 'crm.view', 'crm')
register_channel('commerce', 'commerce.view', 'ecommerce')



