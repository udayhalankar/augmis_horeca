import hashlib
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.services.access import permission_codes
from . import models as m, schemas as s, service
from .registry import BY_KEY, RESOURCES

router = APIRouter(prefix='/api/v1/masters', tags=['Master data'])


@router.get('/catalog')
def catalog(user: User = Depends(current_user)):
    grants = permission_codes(user)
    resources = []
    for resource in RESOURCES:
        read_permission = 'pricing.view' if resource.key == 'price-lists' else resource.permission + '.view'
        write_permission = 'pricing.manage' if resource.key == 'price-lists' else resource.permission + '.manage'
        if read_permission not in grants:
            continue
        schema = resource.schema.model_json_schema()
        if resource.key == 'suppliers' and 'masters.supplier_bank.view' not in grants:
            schema['properties'] = {k: v for k, v in schema['properties'].items() if not v.get('bank')}
        resources.append({'key': resource.key, 'title': resource.title, 'group': resource.group,
                          'can_manage': write_permission in grants, 'schema': schema})
    return resources


@router.get('/lookups/{resource_key}')
def lookups(resource_key: str, q: str = Query(default='', max_length=100),
            page: int = Query(default=1, ge=1), include: uuid.UUID | None = None,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    grants = permission_codes(user)
    pricing_lookup = 'pricing.view' in grants and resource_key in ('products', 'customers', 'uoms', 'price-lists', 'product-categories')
    if not pricing_lookup and not any(p.startswith('masters.') and p.endswith('.view') for p in grants):
        fail(403, 'permission_denied', 'Master data access is required.')
    if resource_key == 'users':
        model, label, code = User, User.full_name, User.email
    else:
        resource = BY_KEY.get(resource_key)
        if not resource:
            fail(404, 'not_found', 'Unknown lookup.')
        # Reference selection exposes only IDs, codes, names and active state.
        model, label, code = resource.model, resource.model.name, resource.model.code
    query = select(model.id, label.label('name'), code.label('code'), model.is_active).where(model.company_id == user.company_id)
    if include:
        query = query.where(model.id == include)
    else:
        query = query.where(model.is_active, or_(label.icontains(q, autoescape=True), code.icontains(q, autoescape=True)))
    return [dict(row._mapping) for row in db.execute(query.order_by(label).offset((page - 1) * 50).limit(50))]


def register(resource):
    read = require_permission('pricing.view' if resource.key == 'price-lists' else resource.permission + '.view')
    write = require_permission('pricing.manage' if resource.key == 'price-lists' else resource.permission + '.manage')

    def listing(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1),
                page_size: int = Query(default=25, ge=1, le=100), active: bool | None = None,
                user: User = Depends(read), db: Session = Depends(get_db)):
        model = resource.model
        query = select(model).where(model.company_id == user.company_id)
        if q:
            query = query.where(or_(model.code.icontains(q, autoescape=True), model.name.icontains(q, autoescape=True)))
        if active is not None:
            query = query.where(model.is_active == active)
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        return {'items': [service.output(resource, item, user) for item in db.scalars(
                    query.order_by(model.code, model.id).offset((page - 1) * page_size).limit(page_size))],
                'total': total, 'page': page, 'page_size': page_size}

    def detail(record_id: uuid.UUID, user: User = Depends(read), db: Session = Depends(get_db)):
        return service.output(resource, service.company_record(db, resource.model, record_id, user.company_id), user)

    def create(data, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
        return service.save(db, resource, data, user, request.state.request_id)

    def update(record_id: uuid.UUID, data, request: Request, user: User = Depends(write), db: Session = Depends(get_db)):
        return service.save(db, resource, data, user, request.state.request_id, record_id)

    create.__annotations__['data'] = resource.schema
    update.__annotations__['data'] = resource.schema
    for suffix, handler, methods, response in [('', listing, ['GET'], s.Page[resource.schema]),
        ('', create, ['POST'], s.Record[resource.schema]), ('/{record_id}', detail, ['GET'], s.Record[resource.schema]),
        ('/{record_id}', update, ['PUT'], s.Record[resource.schema])]:
        router.add_api_route('/' + resource.key + suffix, handler, methods=methods,
            response_model=response, name=f'{handler.__name__}_{resource.key}', operation_id=f'{handler.__name__}_{resource.key.replace("-", "_")}')


for resource in RESOURCES:
    register(resource)


@router.get('/suppliers/{supplier_id}/bank-account')
def bank_account(supplier_id: uuid.UUID, request: Request,
                 user: User = Depends(require_permission('masters.supplier_bank.view')), db: Session = Depends(get_db)):
    if 'masters.suppliers.view' not in permission_codes(user):
        fail(403, 'permission_denied', 'Supplier access is required.')
    item = service.company_record(db, m.Supplier, supplier_id, user.company_id)
    data = service.values(BY_KEY['suppliers'], item, user, reveal=True)
    service.audit(db, user, request.state.request_id, 'suppliers.bank_revealed', 'suppliers', item.id)
    db.commit()
    return {'bank_account': data['bank_account']}


def file_info(item):
    return {'id': item.id, 'filename': item.filename, 'content_type': item.content_type,
            'size_bytes': item.size_bytes, 'created_at': item.created_at}


@router.get('/products/{product_id}/files')
def files(product_id: uuid.UUID, user: User = Depends(require_permission('masters.products.view')), db: Session = Depends(get_db)):
    service.company_record(db, m.Product, product_id, user.company_id)
    return [file_info(f) for f in db.scalars(select(m.ProductAttachment).where(m.ProductAttachment.company_id == user.company_id,
        m.ProductAttachment.product_id == product_id, m.ProductAttachment.is_active).order_by(m.ProductAttachment.created_at))]


@router.post('/products/{product_id}/files')
async def upload(product_id: uuid.UUID, request: Request, file: UploadFile = File(),
                 user: User = Depends(require_permission('masters.products.manage')), db: Session = Depends(get_db)):
    service.company_record(db, m.Product, product_id, user.company_id)
    data = await file.read(10 * 1024 * 1024 + 1)
    await file.close()
    if not data or len(data) > 10 * 1024 * 1024:
        fail(413, 'file_size', 'Choose a nonempty file up to 10 MB.')
    filename = re.sub(r'[^\w .()-]', '_', Path(file.filename or 'document').name)[:200]
    ext = Path(filename).suffix.lower()
    types = {'.png': ('image/png', data.startswith(b'\x89PNG\r\n\x1a\n')),
        '.jpg': ('image/jpeg', data.startswith(b'\xff\xd8\xff')), '.jpeg': ('image/jpeg', data.startswith(b'\xff\xd8\xff')),
        '.webp': ('image/webp', data.startswith(b'RIFF') and data[8:12] == b'WEBP'),
        '.pdf': ('application/pdf', data.startswith(b'%PDF-')), '.txt': ('text/plain', b'\x00' not in data)}
    if ext not in types or not types[ext][1]:
        fail(415, 'file_type', 'Use a valid PNG, JPEG, WEBP, PDF or text document.')
    if ext == '.txt':
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            fail(415, 'file_type', 'Text files must use UTF-8.')
    storage = get_settings().upload_dir
    storage.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex
    target = storage / key
    target.write_bytes(data)
    item = m.ProductAttachment(company_id=user.company_id, product_id=product_id, filename=filename,
        content_type=types[ext][0], size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), storage_key=key)
    try:
        db.add(item)
        db.flush()
        service.audit(db, user, request.state.request_id, 'products.file_uploaded', 'products', product_id,
            after={'file_id': str(item.id), 'filename': filename, 'sha256': item.sha256})
        db.commit()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return file_info(item)


@router.get('/products/{product_id}/files/{file_id}')
def download(product_id: uuid.UUID, file_id: uuid.UUID, user: User = Depends(require_permission('masters.products.view')),
             db: Session = Depends(get_db)):
    item = service.company_record(db, m.ProductAttachment, file_id, user.company_id)
    if item.product_id != product_id or not item.is_active:
        fail(404, 'file_not_found', 'This file is unavailable.')
    target = get_settings().upload_dir / item.storage_key
    if not target.is_file():
        fail(404, 'file_not_found', 'This file is unavailable.')
    return FileResponse(target, media_type=item.content_type, filename=item.filename, content_disposition_type='attachment')


@router.delete('/products/{product_id}/files/{file_id}')
def remove_file(product_id: uuid.UUID, file_id: uuid.UUID, request: Request,
                user: User = Depends(require_permission('masters.products.manage')), db: Session = Depends(get_db)):
    item = service.company_record(db, m.ProductAttachment, file_id, user.company_id, lock=True)
    if item.product_id != product_id:
        fail(404, 'file_not_found', 'This file is unavailable.')
    item.is_active = False
    service.audit(db, user, request.state.request_id, 'products.file_removed', 'products', product_id, after={'file_id': str(file_id)})
    db.commit()
    return {'status': 'removed'}
