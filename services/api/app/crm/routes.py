import csv
import io
import re
import uuid
from datetime import date
from pathlib import Path
from decimal import Decimal
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field, ValidationError
from sqlalchemy import func, select, or_
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters import models as master
from app.masters.service import audit, check_version, company_record
from app.services.access import permission_codes
from . import models as m, schemas as s, service as svc
from .registry import RESOURCES, BY_KEY

router = APIRouter(prefix='/api/v1/crm', tags=['CRM & field sales'])
read = require_permission('crm.view')
write = require_permission('crm.write')
manage = require_permission('crm.manage')


def search_conditions(model, q):
    conditions = [getattr(model, key).icontains(q, autoescape=True) for key in ('name', 'title', 'notes', 'description') if hasattr(model, key)]
    for key, reference, label in [('prospect_id', m.Prospect, m.Prospect.name), ('customer_id', master.Customer, master.Customer.name),
                                   ('product_id', master.Product, master.Product.name), ('executive_id', User, User.full_name)]:
        if hasattr(model, key):
            conditions.append(select(reference.id).where(reference.id == getattr(model, key), reference.company_id == model.company_id,
                                                       label.icontains(q, autoescape=True)).correlate(model).exists())
    return conditions
@router.get('/catalog')
def catalog(user: User = Depends(read)):
    result = []
    for resource in RESOURCES:
        schema = resource.schema.model_json_schema()
        if not svc.manager(user):
            schema['properties'].pop('executive_id', None)
            if resource.key == 'prospects':
                for key in ('latitude', 'longitude', 'location_id'): schema['properties'].pop(key, None)
        result.append({'key': resource.key, 'title': resource.title, 'group': 'crm', 'schema': schema,
            'can_manage': 'crm.write' in permission_codes(user) and not resource.readonly and (not resource.manager_only or svc.manager(user)),
            'readonly': resource.readonly})
    return result

@router.get('/policy', response_model=s.CRMPolicyInput)
def get_policy(user: User = Depends(read), db: Session = Depends(get_db)):
    item = svc.policy(db, user)
    return {key: getattr(item, key) for key in s.CRMPolicyInput.model_fields}

@router.put('/policy', response_model=s.CRMPolicyInput)
def update_policy(data: s.CRMPolicyInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    svc.lock_company(db, user)
    item = db.get(m.CRMPolicy, user.company_id)
    if item: check_version(item, data.version)
    elif data.version not in (None, 1): fail(409, 'edit_conflict', 'Reload the CRM policy.')
    before = {key: getattr(item, key) for key in s.CRMPolicyInput.model_fields} if item else None
    if not item: item = m.CRMPolicy(company_id=user.company_id, version=1); db.add(item)
    for key, value in data.model_dump(exclude={'version'}).items(): setattr(item, key, value)
    item.version += 1; db.flush()
    result = {key: getattr(item, key) for key in s.CRMPolicyInput.model_fields}
    audit(db, user, request.state.request_id, 'crm.policy.updated', 'crm-policy', user.company_id, before, result); db.commit()
    return result

@router.get('/lookups/{resource}')
def lookups(resource: str, q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1),
            include: uuid.UUID | None = None, user: User = Depends(read), db: Session = Depends(get_db)):
    if resource == 'executives':
        query = select(User).where(User.company_id == user.company_id, User.is_active)
        if not svc.manager(user) and 'crm.all.view' not in permission_codes(user): query = query.where(User.id == user.id)
        rows = [row for row in db.scalars(query.order_by(User.full_name)) if 'crm.write' in permission_codes(row)]
        rows = [row for row in rows if row.id == include] if include else [row for row in rows if q.casefold() in (row.full_name + row.email).casefold()]
        return [{'id': row.id, 'name': row.full_name, 'code': row.email, 'is_active': True} for row in rows[(page-1)*50:page*50]]
    if resource == 'customers':
        query = select(master.Customer).where(master.Customer.company_id == user.company_id, master.Customer.is_active, master.Customer.status == 'active')
        if not svc.manager(user) and 'crm.all.view' not in permission_codes(user): query = query.where(master.Customer.sales_executive_id == user.id)
        label = master.Customer.name
    elif resource in ('prospects', 'visits', 'opportunities'):
        model = BY_KEY[resource].model
        query = svc.query_for(db, model, user)
        label = model.name if resource == 'prospects' else model.title if resource == 'opportunities' else model.notes
        if resource == 'prospects' and not include: query = query.where(model.status.notin_(['disqualified', 'converted']))
    else: fail(404, 'not_found', 'Unknown CRM lookup.')
    model = master.Customer if resource == 'customers' else BY_KEY[resource].model
    query = query.where(model.id == include) if include else query.where(or_(*search_conditions(model, q)))
    rows = db.scalars(query.order_by(label, model.id).offset((page-1)*50).limit(50))
    return [{'id': row.id, 'name': getattr(row, 'name', None) or getattr(row, 'title', None) or f'Visit {row.started_at:%Y-%m-%d %H:%M}',
             'code': getattr(row, 'code', '') or str(row.id)[:8], 'is_active': True} for row in rows]

class ImportInput(s.Command):
    rows: list[s.ProspectInput] = Field(min_length=1, max_length=500)

@router.post('/prospects/import-preview')
async def import_preview(file: UploadFile = File(), user: User = Depends(manage), db: Session = Depends(get_db)):
    raw = await file.read(1024*1024 + 1); await file.close()
    if not raw or len(raw) > 1024*1024: fail(413, 'csv_size', 'Choose a CSV file up to 1 MB and 500 rows.')
    try:
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')), strict=True)
        headers = reader.fieldnames or []
        allowed = set(s.ProspectInput.model_fields) - {'version', 'executive_id', 'territory_id'}
        if 'name' not in headers or len(headers) != len(set(headers)) or set(headers) - allowed:
            fail(422, 'csv_headers', 'Use unique exact field headers including name. Download the column list shown in the import screen.')
        result = []
        for number, row in enumerate(reader, 2):
            if len(result) >= 500: fail(413, 'csv_rows', 'Split the directory into files of at most 500 rows.')
            try:
                if None in row: raise ValueError('Unexpected extra columns.')
                data = s.ProspectInput(**{k: v for k, v in row.items() if v not in ('', None)})
                duplicate = bool(svc.duplicates(db, data, user))
                result.append({'row': number, 'values': data.model_dump(mode='json'), 'duplicate': duplicate, 'error': None})
            except ValidationError as exc:
                result.append({'row': number, 'values': None, 'duplicate': False, 'error': '; '.join('.'.join(map(str, e['loc'])) + ': ' + e['msg'] for e in exc.errors())})
            except ValueError as exc:
                result.append({'row': number, 'values': None, 'duplicate': False, 'error': str(exc)})
        return {'rows': result, 'total': len(result)}
    except (UnicodeDecodeError, csv.Error): fail(422, 'invalid_csv', 'Use a valid UTF-8 CSV file.')

@router.post('/prospects/import')
def import_rows(data: ImportInput, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    def execute():
        created, skipped = [], 0
        candidates = list(db.scalars(select(m.Prospect).where(m.Prospect.company_id == user.company_id)))
        for row in data.rows:
            if svc.duplicates(db, row, user, candidates=candidates): skipped += 1; continue
            item = svc.save(db, BY_KEY['prospects'], row, user, request.state.request_id, commit=False, duplicate_candidates=candidates)
            created.append(item['id'])
            candidates.append(db.get(m.Prospect, uuid.UUID(item['id'])))
        return {'created': len(created), 'skipped_duplicates': skipped, 'ids': created}, 'prospect-import', data.command_id
    return svc.command(db, user, request.state.request_id, 'prospects.import', data, execute)

@router.get('/dashboard')
def dashboard(starts_on: date | None = None, ends_on: date | None = None,
              user: User = Depends(read), db: Session = Depends(get_db)):
    today = svc.local_today(db, user); start = starts_on or today.replace(day=1); end = ends_on or today
    if end < start or (end-start).days > 366: fail(422, 'dashboard_period', 'Choose an ordered date range of at most 367 days.')
    from zoneinfo import ZoneInfo
    from app.admin.models import CompanySettings
    settings = db.get(CompanySettings, user.company_id)
    tz = ZoneInfo(settings.timezone if settings else 'Asia/Kolkata')
    within = lambda value: value is not None and start <= value.astimezone(tz).date() <= end
    prospects = list(db.scalars(svc.query_for(db, m.Prospect, user)))
    visits = [v for v in db.scalars(svc.query_for(db, m.Visit, user)) if within(v.started_at)]
    opportunities = list(db.scalars(svc.query_for(db, m.Opportunity, user)))
    expenses = [e for e in db.scalars(svc.query_for(db, m.Expense, user)) if start <= e.expense_date <= end]
    samples = [s for s in db.scalars(svc.query_for(db, m.Sample, user)) if within(s.created_at)]
    executives = {v.executive_id for v in [*prospects, *visits, *opportunities, *expenses]}
    if svc.manager(user) or 'crm.all.view' in permission_codes(user):
        executives.update(person.id for person in db.scalars(select(User).where(User.company_id == user.company_id, User.is_active)) if 'crm.write' in permission_codes(person))
    else: executives = {user.id}
    performance = []
    for ident in sorted(executives, key=str):
        person = company_record(db, User, ident, user.company_id)
        leads = [p for p in prospects if p.executive_id == ident and within(p.created_at)]
        conversions = sum(p.executive_id == ident and within(p.converted_at) and svc.is_new_account(db, p, user) for p in prospects)
        pipeline = [o for o in opportunities if o.executive_id == ident and o.stage not in ('won', 'lost')]
        performance.append({'executive_id': str(ident), 'name': person.full_name, 'prospects_added': len(leads),
            'new_accounts': conversions, 'visits': sum(v.executive_id == ident and v.ended_at is not None for v in visits),
            'pipeline_value': str(sum((o.expected_value for o in pipeline), Decimal(0))),
            'weighted_pipeline': str(sum((o.expected_value * o.probability / 100 for o in pipeline), Decimal(0))),
            'sales': None, 'collections': None})
    converted = sum(within(p.converted_at) and svc.is_new_account(db, p, user) for p in prospects)
    eligible = [p for p in prospects if within(p.created_at)]
    cohort_converted = sum(p.converted_at is not None and p.converted_at.astimezone(tz).date() <= end for p in eligible)
    return {'starts_on': start, 'ends_on': end, 'currency': settings.currency if settings else 'INR',
        'prospects_added': len(eligible), 'new_accounts': converted, 'cohort_conversion_percent': round(cohort_converted * 100 / len(eligible), 2) if eligible else None,
        'completed_visits': sum(v.ended_at is not None for v in visits), 'open_visits': sum(v.ended_at is None for v in visits),
        'open_opportunities': sum(o.stage not in ('won', 'lost') for o in opportunities),
        'pipeline_value': str(sum((o.expected_value for o in opportunities if o.stage not in ('won', 'lost')), Decimal(0))),
        'pipeline_as_of': utcnow(), 'sales': None, 'collections': None,
        'financial_actuals_status': 'Sales and collections will use posted invoices and receipts from the Sales/Finance milestones.',
        'sample_cost': str(sum((s.sample_cost for s in samples), Decimal(0))),
        'sample_conversion_percent': round(sum(s.outcome == 'converted' for s in samples)*100/len(samples), 2) if samples else None,
        'submitted_expenses': sum(e.status == 'submitted' for e in expenses),
        'approved_expense_amount': str(sum((e.amount for e in expenses if e.status == 'approved'), Decimal(0))),
        'performance': performance}

@router.get('/field-state')
def field_state(user: User = Depends(read), db: Session = Depends(get_db)):
    attendance = db.scalar(select(m.Attendance).where(m.Attendance.company_id == user.company_id, m.Attendance.executive_id == user.id, m.Attendance.ended_at.is_(None)))
    visit = db.scalar(select(m.Visit).where(m.Visit.company_id == user.company_id, m.Visit.executive_id == user.id, m.Visit.ended_at.is_(None)))
    return {'today': svc.local_today(db, user), 'attendance': svc.output(db, BY_KEY['attendance'], attendance, user) if attendance else None,
            'visit': svc.output(db, BY_KEY['visits'], visit, user) if visit else None}

@router.post('/attendance/start', response_model=s.CRMRecord)
def day_start(data: s.DayCommand, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, 'attendance.start', data, lambda: svc.start_day(db, user, data))

@router.post('/attendance/end', response_model=s.CRMRecord)
def day_end(data: s.DayCommand, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, 'attendance.end', data, lambda: svc.end_day(db, user, data))

@router.post('/visits/nearby')
def visit_nearby(data: s.Position, user: User = Depends(write), db: Session = Depends(get_db)):
    """Who is the executive standing at? Suggests the assigned prospect/customer for one-tap check-in."""
    return svc.nearby(db, user, data)

@router.post('/visits/start', response_model=s.CRMRecord)
def visit_start(data: s.VisitStart, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, 'visits.start', data, lambda: svc.start_visit(db, user, data))

@router.post('/visits/{ident}/finish', response_model=s.CRMRecord)
def visit_finish(ident: uuid.UUID, data: s.VisitFinish, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, f'visits.{ident}.finish', data, lambda: svc.finish_visit(db, user, ident, data))

@router.post('/visits/{ident}/notes', response_model=s.CRMRecord)
def visit_notes(ident: uuid.UUID, data: s.VisitNote, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, f'visits.{ident}.notes', data, lambda: svc.visit_note(db, user, ident, data))

@router.post('/expenses/{ident}/decision', response_model=s.CRMRecord)
def expense_decision(ident: uuid.UUID, data: s.ExpenseDecision, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, f'expenses.{ident}.decision', data, lambda: svc.expense_decision(db, user, ident, data))

@router.post('/prospects/{ident}/convert', response_model=s.CRMRecord)
def prospect_convert(ident: uuid.UUID, data: s.ConvertProspect, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
    return svc.command(db, user, request.state.request_id, f'prospects.{ident}.convert', data, lambda: svc.convert(db, user, ident, data))

@router.post('/prospects/{ident}/reassign', response_model=s.CRMRecord)
def reassign(ident: uuid.UUID, data: s.Reassign, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    svc.lock_company(db, user); item = svc.get(db, m.Prospect, ident, user); check_version(item, data.version)
    svc.executive(db, data.executive_id, user)
    if item.status == 'converted': fail(409, 'prospect_converted', 'Reassign the linked customer in Master Data.')
    if data.territory_id:
        territory = company_record(db, master.Territory, data.territory_id, user.company_id)
        if not territory.is_active: fail(422, 'inactive_territory', 'Choose an active territory.')
    if db.scalar(select(m.Visit.id).where(m.Visit.company_id == user.company_id, m.Visit.prospect_id == ident, m.Visit.ended_at.is_(None))):
        fail(409, 'visit_in_progress', 'Finish the prospect visit before reassignment.')
    before = svc.output(db, BY_KEY['prospects'], item, user)
    item.executive_id = data.executive_id; item.territory_id = data.territory_id; item.version += 1
    for model, condition in [(m.WorkPlan, m.WorkPlan.status == 'planned'), (m.Opportunity, m.Opportunity.stage.notin_(['won', 'lost']))]:
        for activity in db.scalars(select(model).where(model.company_id == user.company_id, model.prospect_id == ident, condition).order_by(model.created_at)):
            if model == m.WorkPlan:
                last = db.scalar(select(func.max(m.WorkPlan.route_sequence)).where(m.WorkPlan.company_id == user.company_id,
                    m.WorkPlan.executive_id == data.executive_id, m.WorkPlan.work_date == activity.work_date, m.WorkPlan.status == 'planned')) or 0
                activity.route_sequence = last + 1
            activity.executive_id = data.executive_id; activity.version += 1; db.flush()
    db.flush(); result = svc.output(db, BY_KEY['prospects'], item, user)
    audit(db, user, request.state.request_id, 'crm.prospect.reassigned', 'prospects', ident, before, {**result, 'reason': data.reason}); db.commit()
    return result

# Fixed command/import paths above must be registered before UUID resource paths.
def register(resource):
    def listing(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1),
                page_size: int = Query(default=25, ge=1, le=100), executive_id: uuid.UUID | None = None,
                work_date: date | None = None, status: str | None = Query(default=None, max_length=30),
                user: User = Depends(read), db: Session = Depends(get_db)):
        model = resource.model; query = svc.query_for(db, model, user)
        if executive_id: query = query.where(model.executive_id == executive_id)
        if work_date and hasattr(model, 'work_date'): query = query.where(model.work_date == work_date)
        if status and hasattr(model, 'status'): query = query.where(model.status == status)
        if q:
            conditions = search_conditions(model, q)
            if conditions: query = query.where(or_(*conditions))
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        order = [model.work_date, model.route_sequence] if model == m.WorkPlan else [model.created_at.desc(), model.id]
        return {'items': [svc.output(db, resource, row, user) for row in db.scalars(query.order_by(*order).offset((page-1)*page_size).limit(page_size))],
                'total': total, 'page': page, 'page_size': page_size}
    def detail(ident: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
        return svc.output(db, resource, svc.get(db, resource.model, ident, user), user)
    def create(data, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
        return svc.save(db, resource, data, user, request.state.request_id)
    def update(ident: uuid.UUID, data, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
        return svc.save(db, resource, data, user, request.state.request_id, ident)
    create.__annotations__['data'] = resource.schema; update.__annotations__['data'] = resource.schema
    routes = [('', listing, ['GET'], s.CRMPage), ('/{ident}', detail, ['GET'], s.CRMRecord)]
    if not resource.readonly: routes += [('', create, ['POST'], s.CRMRecord), ('/{ident}', update, ['PUT'], s.CRMRecord)]
    for suffix, handler, methods, response in routes:
        router.add_api_route('/'+resource.key+suffix, handler, methods=methods, response_model=response,
            operation_id=f'crm_{handler.__name__}_{resource.key.replace("-", "_")}')

for resource in RESOURCES: register(resource)

@router.get('/expenses/{ident}/files')
def expense_files(ident: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
    svc.get(db, m.Expense, ident, user)
    return [file_info(row) for row in db.scalars(select(m.ExpenseAttachment).where(m.ExpenseAttachment.company_id == user.company_id, m.ExpenseAttachment.expense_id == ident))]

def file_info(row):
    return {'id': row.id, 'filename': row.filename, 'content_type': row.content_type, 'size_bytes': row.size, 'created_at': row.created_at}

@router.post('/expenses/{ident}/files')
async def upload_expense_file(ident: uuid.UUID, request: Request, file: UploadFile = File(), user: User = Depends(write), db: Session = Depends(get_db)):
    svc.lock_company(db, user); expense = svc.get(db, m.Expense, ident, user)
    if expense.executive_id != user.id or expense.status not in ('draft', 'rejected'):
        fail(403, 'expense_locked', 'Only the claimant can attach files to a draft or rejected expense.')
    data = await file.read(10*1024*1024 + 1); await file.close()
    if not data or len(data) > 10*1024*1024: fail(413, 'file_size', 'Choose a receipt up to 10 MB.')
    filename = re.sub(r'[^\w .()-]', '_', Path(file.filename or 'receipt').name)[:200]
    ext = Path(filename).suffix.lower()
    formats = {'.pdf': ('application/pdf', data.startswith(b'%PDF-')), '.png': ('image/png', data.startswith(b'\x89PNG\r\n\x1a\n')),
        '.jpg': ('image/jpeg', data.startswith(b'\xff\xd8\xff')), '.jpeg': ('image/jpeg', data.startswith(b'\xff\xd8\xff')),
        '.webp': ('image/webp', data.startswith(b'RIFF') and data[8:12] == b'WEBP')}
    if ext not in formats or not formats[ext][1]: fail(415, 'file_type', 'Choose a valid JPEG, PNG, WEBP or PDF receipt.')
    storage = get_settings().upload_dir; storage.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex; path = storage / key; path.write_bytes(data)
    try:
        row = m.ExpenseAttachment(company_id=user.company_id, expense_id=ident, filename=filename,
            content_type=formats[ext][0], storage_key=key, size=len(data))
        db.add(row); expense.version += 1; db.flush()
        audit(db, user, request.state.request_id, 'crm.expense.receipt_attached', 'expenses', ident, after=file_info(row)); db.commit()
    except Exception: path.unlink(missing_ok=True); raise
    return file_info(row)

@router.get('/expenses/{ident}/files/{file_id}')
def download_expense_file(ident: uuid.UUID, file_id: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
    svc.get(db, m.Expense, ident, user)
    row = company_record(db, m.ExpenseAttachment, file_id, user.company_id)
    path = get_settings().upload_dir / row.storage_key
    if row.expense_id != ident or not path.is_file(): fail(404, 'file_not_found', 'This receipt is unavailable.')
    return FileResponse(path, media_type=row.content_type, filename=row.filename, content_disposition_type='attachment')



@router.delete('/allocations/{ident}')
def remove_allocation(ident: uuid.UUID, request: Request, version: int = Query(ge=1),
                      user: User = Depends(manage), db: Session = Depends(get_db)):
    svc.lock_company(db, user)
    item = svc.get(db, m.TerritoryAllocation, ident, user); check_version(item, version)
    audit(db, user, request.state.request_id, 'crm.allocation.removed', 'allocations', ident,
          before=svc.output(db, BY_KEY['allocations'], item, user))
    item.is_active = False; item.version += 1; db.commit()
    return {'removed': True}


