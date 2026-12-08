import csv
import hashlib
import io
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import Company, User
from app.admin.models import CompanySettings
from app.db.session import get_db
from app.masters import models as master
from app.masters.service import audit, check_version, company_record
from app.sales import common as c, models as sales, schemas as ss
from . import models as m, schemas as s, service as v
router = APIRouter(prefix='/api/v1',tags=['Customer storefront'])
customer_user = require_permission('commerce.customer')

@router.get('/public/stores/{slug}')
def store(slug:str,db:Session=Depends(get_db)):
    row = v.public_store(db,slug)
    return {'slug':row.slug,'title':row.title,'introduction':row.introduction,'config':s.store_config(row.config)}

@router.get('/public/stores/{slug}/categories')
def categories(slug:str,db:Session=Depends(get_db)):
    store = v.public_store(db,slug)
    products = db.scalars(select(master.Product).where(master.Product.company_id == store.company_id,master.Product.is_active,master.Product.publish_to_ecommerce))
    from .fulfilment import availability,Supply
    supply=Supply(db,store.company_id)
    products=[row for row in products if row.in_catalogue and row.catalogue_status=='approved' and row.sales_eligible and row.item_type=='stock_goods' and db.get(master.Uom,row.sales_uom_id).is_active]
    products=[row for row in products if (lambda a:a['policy']!='hide' or a['status']=='in_stock')(availability(db,row,public=True,supply=supply))]
    ids = {ident for row in products for ident in (row.category_id,row.subcategory_id) if ident}
    rows = list(db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == store.company_id,master.ProductCategory.is_active)))
    for _ in range(len(rows)):
        parents = {row.parent_id for row in rows if row.id in ids and row.parent_id}
        if parents.issubset(ids): break
        ids.update(parents)
    # Cover photo and product count per category (descendants included), for the visual category picker.
    parent = {row.id:row.parent_id for row in rows}
    def lineage(ident):
        seen = set()
        while ident and ident not in seen: seen.add(ident); yield ident; ident = parent.get(ident)
    image = {}
    if products:
        media = db.execute(select(master.ProductAttachment.product_id,master.ProductAttachment.id).join(m.ProductMedia,m.ProductMedia.attachment_id == master.ProductAttachment.id).where(
            m.ProductMedia.company_id == store.company_id,m.ProductMedia.is_published,master.ProductAttachment.company_id == store.company_id,
            master.ProductAttachment.product_id.in_([row.id for row in products]),master.ProductAttachment.is_active,
            master.ProductAttachment.content_type.in_(['image/png','image/jpeg','image/webp'])).order_by(m.ProductMedia.sort_order,m.ProductMedia.created_at))
        for product_id,attachment_id in media: image.setdefault(product_id,attachment_id)
    count, cover = {}, {}
    for row in sorted(products,key=lambda r:r.name):
        for ident in {a for start in (row.category_id,row.subcategory_id) for a in lineage(start)}:
            count[ident] = count.get(ident,0)+1
            if row.id in image: cover.setdefault(ident,image[row.id])
    return [{'id':row.id,'name':row.name,'parent_id':row.parent_id,'product_count':count.get(row.id,0),
        'image_url':f'/public/stores/{store.slug}/images/{cover[row.id]}' if row.id in cover else None} for row in rows if row.id in ids]

@router.get('/public/stores/{slug}/products')
def products(slug:str,q:str=Query(default='',max_length=100),category:list[uuid.UUID]=Query(default=[],max_length=100),page:int=Query(default=1,ge=1,le=10000),
             availability:list[Literal['in_stock','backorder']]=Query(default=[]),kind:list[Literal['simple','configurable','grouped','bundle']]=Query(default=[]),
             flag:list[Literal['is_new','featured']]=Query(default=[]),rating:int|None=Query(default=None,ge=1,le=5),
             attr:list[str]=Query(default=[],max_length=30,description='Attribute filters as "Label:Value", e.g. Material:Paper'),db:Session=Depends(get_db)):
    from .catalog import parse_filters
    if any(len(a) > 110 for a in attr): fail(422,'filter_too_long','Attribute filters are limited to 110 characters.')
    return v.catalogue(db,v.public_store(db,slug),q,category,page,parse_filters(availability,kind,flag,rating,attr))

def stored_file(item,inline=False):
    root = get_settings().upload_dir.resolve(); target = (root/item.storage_key).resolve()
    if not target.is_relative_to(root) or not target.is_file(): fail(404,'file_unavailable','This attachment is unavailable.')
    return FileResponse(target,media_type=item.content_type,filename=item.filename,content_disposition_type='inline' if inline else 'attachment',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

@router.get('/public/stores/{slug}/items/{key}')
def product_page(slug:str,key:str,db:Session=Depends(get_db)):
    if not re.match(r'^[A-Za-z0-9_.\-/]{1,120}$',key): fail(404,'product_unavailable','This product is not available in the storefront.')
    from .catalog import product_page as page
    from .engagement import ratings
    store = v.public_store(db,slug); out = page(db,store,key)
    out['rating'] = ratings(db,store.company_id,[uuid.UUID(str(out['id']))]).get(uuid.UUID(str(out['id'])))
    return out

@router.get('/public/stores/{slug}/images/{ident}')
def image(slug:str,ident:uuid.UUID,db:Session=Depends(get_db)):
    store = v.public_store(db,slug)
    item = company_record(db,master.ProductAttachment,ident,store.company_id)
    v.published(db,store.company_id,item.product_id)
    media = db.scalar(select(m.ProductMedia).where(m.ProductMedia.company_id == store.company_id,m.ProductMedia.attachment_id == item.id,m.ProductMedia.is_published))
    if not media or not item.is_active or item.content_type not in ('image/png','image/jpeg','image/webp'): fail(404,'image_unavailable','This image is not published.')
    return stored_file(item,True)

@router.get('/commerce/admin/settings')
def settings(user:User=Depends(require_permission('commerce.manage')),db:Session=Depends(get_db)): return v.store_data(db,user.company_id)

@router.put('/commerce/admin/settings')
def save_settings(data:s.StoreInput,request:Request,user:User=Depends(require_permission('commerce.manage')),db:Session=Depends(get_db)):
    def execute():
        if db.scalar(select(m.Store.company_id).where(m.Store.slug == data.slug,m.Store.company_id != user.company_id)): fail(409,"store_slug_used","Choose another storefront code.")
        row = db.get(m.Store,user.company_id)
        if row: check_version(row,data.version); row.version += 1
        elif data.version is not None: fail(409,'edit_conflict','Reload store settings.')
        else: row = m.Store(company_id=user.company_id); db.add(row)
        for ident in data.fulfilment.warehouse_ids:company_record(db,master.Warehouse,ident,user.company_id)
        row.fulfilment=data.fulfilment.model_dump(mode='json')
        featured = data.config.home.featured_category_ids
        for ident in featured: company_record(db,master.ProductCategory,ident,user.company_id)
        if len(set(featured))!=len(featured): fail(422,'featured_duplicate','Feature each category once.')
        row.config=data.config.model_dump(mode='json')
        for key in ('slug','title','introduction','is_enabled'): setattr(row,key,getattr(data,key))
        db.flush(); return v.store_data(db,user.company_id)
    return c.command(db,user,request.state.request_id,'commerce.settings',data,execute)

@router.get('/commerce/admin/access')
def access(q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user:User=Depends(require_permission('commerce.accounts.manage')),db:Session=Depends(get_db)):
    statement = select(m.CustomerAccess).join(User,User.id == m.CustomerAccess.user_id).where(m.CustomerAccess.company_id == user.company_id)
    if q: statement = statement.where(User.email.icontains(q,autoescape=True))
    return [{'id':row.id,'user_id':row.user_id,'email':company_record(db,User,row.user_id,user.company_id).email,'customer_id':row.customer_id,
        'customer_name':company_record(db,master.Customer,row.customer_id,user.company_id).name,'is_active':row.is_active,'version':row.version}
        for row in db.scalars(statement.order_by(m.CustomerAccess.created_at.desc()).offset((page-1)*25).limit(25))]

@router.post('/commerce/admin/access')
def save_access(data:s.AccessInput,request:Request,user:User=Depends(require_permission('commerce.accounts.manage')),db:Session=Depends(get_db)):
    def execute():
        person = company_record(db,User,data.user_id,user.company_id); subject = company_record(db,master.Customer,data.customer_id,user.company_id)
        if not c.permitted(person,'commerce.customer'): fail(422,'customer_role_required','Assign the Customer role to this business login in Users first.')
        row = db.scalar(select(m.CustomerAccess).where(m.CustomerAccess.user_id == person.id,m.CustomerAccess.company_id == user.company_id))
        if row:
            check_version(row,data.version)
            if row.customer_id != subject.id: fail(409,'account_link_immutable','A business login cannot switch customer identity. Provision a separate login.')
            row.version += 1
        elif data.version is not None: fail(409,'edit_conflict','Reload business customer access.')
        else: row = m.CustomerAccess(company_id=user.company_id,user_id=person.id,customer_id=subject.id); db.add(row)
        row.is_active = data.is_active; db.flush(); return {'id':row.id,'version':row.version,'is_active':row.is_active,'customer_id':row.customer_id}
    return c.command(db,user,request.state.request_id,'commerce.access',data,execute)

@router.get('/commerce/admin/media')
def media(product_id:uuid.UUID,user:User=Depends(require_permission('commerce.manage')),db:Session=Depends(get_db)):
    company_record(db,master.Product,product_id,user.company_id)
    rows = db.scalars(select(master.ProductAttachment).where(master.ProductAttachment.company_id == user.company_id,master.ProductAttachment.product_id == product_id,master.ProductAttachment.is_active))
    result = []
    for row in rows:
        publication = db.scalar(select(m.ProductMedia).where(m.ProductMedia.attachment_id == row.id,m.ProductMedia.company_id == user.company_id))
        result.append({'attachment_id':row.id,'filename':row.filename,'content_type':row.content_type,'is_published':publication.is_published if publication else False,'version':publication.version if publication else None,'sort_order':publication.sort_order if publication else 0})
    return result

@router.post('/commerce/admin/media')
def publish_image(data:s.MediaInput,request:Request,user:User=Depends(require_permission('commerce.manage')),db:Session=Depends(get_db)):
    def execute():
        file = company_record(db,master.ProductAttachment,data.attachment_id,user.company_id)
        if not file.is_active or file.content_type not in ('image/png','image/jpeg','image/webp'): fail(422,'image_required','Only active product images can be published. Other product documents remain private.')
        row = db.scalar(select(m.ProductMedia).where(m.ProductMedia.company_id == user.company_id,m.ProductMedia.attachment_id == file.id))
        if row: check_version(row,data.version); row.version += 1
        elif data.version is not None: fail(409,'edit_conflict','Reload product image publication.')
        else: row = m.ProductMedia(company_id=user.company_id,attachment_id=file.id); db.add(row)
        row.is_published = data.is_published; row.sort_order = data.sort_order; db.flush()
        return {'id':row.id,'version':row.version,'is_published':row.is_published}
    return c.command(db,user,request.state.request_id,'commerce.media',data,execute)

@router.get('/portal/me')
def me(user:User=Depends(customer_user),db:Session=Depends(get_db)): return v.me(db,user)

@router.get('/portal/cart')
def cart(user:User=Depends(customer_user),db:Session=Depends(get_db)):
    _,subject,_ = v.identity(db,user); return v.cart_output(v.cart_row(db,user,subject))

@router.put('/portal/cart')
def save_cart(data:s.CartInput,request:Request,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    v.identity(db,user)
    return c.command(db,user,request.state.request_id,'commerce.cart',data,lambda:v.save_cart(db,user,data))

@router.post('/portal/cart/quote')
def quote(user:User=Depends(customer_user),db:Session=Depends(get_db)):
    db.execute(select(Company.id).where(Company.id == user.company_id).with_for_update(read=True)).scalar_one()
    return v.quote_cart(db,user)

@router.post('/portal/checkout')
def checkout(data:s.CheckoutInput,request:Request,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    v.identity(db,user)
    return c.command(db,user,request.state.request_id,'commerce.checkout',data,lambda:v.checkout(db,user,data))

@router.get('/portal/orders')
def orders(page:int=Query(default=1,ge=1),q:str=Query(default='',max_length=80),user:User=Depends(customer_user),db:Session=Depends(get_db)):
    _,subject,_ = v.identity(db,user)
    statement = select(sales.SalesOrder).where(sales.SalesOrder.company_id == user.company_id,sales.SalesOrder.customer_id == subject.id,v.visible_orders())
    if q.strip():
        term = f"%{q.strip().replace('%','').replace('_',chr(92)+'_')}%"
        statement = statement.where(sales.SalesOrder.code.ilike(term) | sales.SalesOrder.input_data['customer_reference'].astext.ilike(term))
    return {'items':[v.order_output(db,row) for row in db.scalars(statement.order_by(sales.SalesOrder.created_at.desc()).offset((page-1)*25).limit(25))],
        'total':db.scalar(select(func.count()).select_from(statement.subquery())),'page':page,'page_size':25}

@router.get('/portal/orders/{ident}')
def order(ident:uuid.UUID,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    _,subject,_ = v.identity(db,user); return v.order_output(db,v.own_order(db,user,subject,ident))

@router.post('/portal/orders/{ident}/reorder')
def reorder(ident:uuid.UUID,data:s.CartInput,request:Request,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    v.identity(db,user)
    if data.lines: fail(422,'reorder_lines','Reorder reads the original order. Cart lines cannot be supplied.')
    return c.command(db,user,request.state.request_id,f'commerce.reorder.{ident}',data,lambda:v.reorder(db,user,ident,data.version))

@router.get('/portal/account')
def account(user:User=Depends(customer_user),db:Session=Depends(get_db)): return v.account(db,user)

@router.get('/portal/statement')
def statement(starts_on:date,ends_on:date,format:Literal["csv","json"]="csv",user:User=Depends(customer_user),db:Session=Depends(get_db)):
    _,subject,_ = v.identity(db,user)
    if starts_on > ends_on or (ends_on-starts_on).days > 366: fail(422,'statement_period','Choose an order activity period of up to 366 days.')
    from zoneinfo import ZoneInfo
    from datetime import datetime,time,timedelta
    timezone = ZoneInfo(db.get(CompanySettings,user.company_id).timezone)
    rows = db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id == user.company_id,sales.SalesOrder.customer_id == subject.id,
        v.visible_orders(),sales.SalesOrder.created_at >= datetime.combine(starts_on,time.min,timezone),sales.SalesOrder.created_at < datetime.combine(ends_on+timedelta(days=1),time.min,timezone)).order_by(sales.SalesOrder.created_at).limit(10001))
    stream = io.StringIO(); writer = csv.writer(stream); writer.writerow(['Order activity statement; not a receivables ledger','Customer: '+subject.code,starts_on,ends_on]); writer.writerow(['Order','Created','Reference','Status','Currency','Total'])
    def safe(value):
        text = str(value or ''); return "'"+text if text[:1] in ('=','+','-','@','\t','\r','\n') else text
    count = 0
    activity = []
    for row in rows:
        count += 1
        if count > 10000: fail(422,'statement_too_large','Choose a shorter statement period.')
        activity.append({'code':row.code,'created_at':row.created_at,'reference':row.input_data.get('customer_reference',''),'status':row.status,'currency':row.currency,'total_amount':row.total_amount})
        writer.writerow([safe(row.code),row.created_at.isoformat(),safe(row.input_data.get('customer_reference','')),row.status,row.currency,row.total_amount])
    if format == "json": return c.encode({"scope":"order_activity","starts_on":starts_on,"ends_on":ends_on,"items":activity})
    return Response(stream.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="order-activity.csv"'})

@router.get('/portal/enquiries')
def enquiries(page:int=Query(default=1,ge=1),user:User=Depends(customer_user),db:Session=Depends(get_db)):
    _,subject,_ = v.identity(db,user)
    return [v.enquiry_output(db,row,user) for row in db.scalars(select(m.PackagingEnquiry).where(m.PackagingEnquiry.company_id == user.company_id,m.PackagingEnquiry.customer_id == subject.id).order_by(m.PackagingEnquiry.created_at.desc()).offset((page-1)*25).limit(25))]

@router.post('/portal/enquiries')
def create_enquiry(data:s.EnquiryInput,request:Request,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    v.identity(db,user)
    def execute():
        _,subject,_ = v.identity(db,user,ordering=True)
        if not v.store_config_for(db,user.company_id)['features']['packaging_enquiries']: fail(409,'enquiries_disabled','Custom packaging enquiries are not available on this storefront.')
        if data.product_id: v.published(db,user.company_id,data.product_id)
        if data.needed_by and data.needed_by < c.today(db,user): fail(422,'enquiry_date','Choose today or a future required date.')
        item = m.PackagingEnquiry(company_id=user.company_id,customer_id=subject.id,user_id=user.id,**data.model_dump(exclude={'command_id','needed_by'}),needed_by=data.needed_by.isoformat() if data.needed_by else None)
        db.add(item); db.flush(); return v.enquiry_output(db,item,user)
    return c.command(db,user,request.state.request_id,'commerce.enquiry.create',data,execute)

@router.post('/portal/enquiries/{ident}/submit')
def submit_enquiry(ident:uuid.UUID,data:ss.VersionCommand,request:Request,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    v.identity(db,user)
    def execute():
        v.identity(db,user,ordering=True); row = v.own_enquiry(db,user,ident); check_version(row,data.version)
        if row.status != 'draft': fail(409,'enquiry_submitted','This enquiry has already been submitted.')
        row.status = 'submitted'; row.version += 1; db.flush(); return v.enquiry_output(db,row,user)
    return c.command(db,user,request.state.request_id,f'commerce.enquiry.{ident}.submit',data,execute)

@router.get('/commerce/admin/enquiries')
def manage_enquiries(page:int=Query(default=1,ge=1),user:User=Depends(require_permission('commerce.enquiries.manage')),db:Session=Depends(get_db)):
    return [v.enquiry_output(db,row,user) for row in db.scalars(select(m.PackagingEnquiry).where(m.PackagingEnquiry.company_id == user.company_id).order_by(m.PackagingEnquiry.created_at.desc()).offset((page-1)*25).limit(25))]

@router.post('/commerce/admin/enquiries/{ident}/review')
def review_enquiry(ident:uuid.UUID,data:s.EnquiryDecision,request:Request,user:User=Depends(require_permission('commerce.enquiries.manage')),db:Session=Depends(get_db)):
    def execute():
        row = company_record(db,m.PackagingEnquiry,ident,user.company_id); check_version(row,data.version)
        allowed = {'submitted':{'in_review','quoted','closed'},'in_review':{'in_review','quoted','closed'},'quoted':{'quoted','closed'}}
        if data.status not in allowed.get(row.status,set()): fail(409,'enquiry_transition','Review a submitted enquiry before providing an offer or closing it.')
        if data.status == 'quoted':
            quote = company_record(db,sales.Quotation,data.quotation_id,user.company_id) if data.quotation_id else None
            if not quote or quote.customer_id != row.customer_id or quote.status != 'approved': fail(422,'approved_quotation_required','Link an approved quotation for this same customer.')
            rev = db.scalar(select(sales.QuotationRevision).where(sales.QuotationRevision.quotation_id == quote.id,sales.QuotationRevision.revision_number == quote.current_revision))
            if rev.valid_until < c.today(db,user): fail(422,'quotation_expired','Link an unexpired approved quotation.')
            row.quotation_id = quote.id
        row.status = data.status; row.response = data.response; row.version += 1; db.flush(); return v.enquiry_output(db,row,user)
    return c.command(db,user,request.state.request_id,f'commerce.enquiry.{ident}.review',data,execute)

@router.post('/portal/enquiries/{ident}/files')
async def upload(ident:uuid.UUID,request:Request,file:UploadFile=File(),user:User=Depends(customer_user),db:Session=Depends(get_db)):
    c.lock(db,user); v.identity(db,user,ordering=True); row = v.own_enquiry(db,user,ident)
    if row.status != 'draft': fail(409,'enquiry_locked','Attachments can be added before requesting the quotation.')
    data = await file.read(10*1024*1024+1); await file.close()
    if not data or len(data) > 10*1024*1024: fail(413,'file_size','Choose a nonempty image or PDF up to 10 MB.')
    filename = re.sub(r'[^\w .()-]','_',Path(file.filename or 'attachment').name)[:200]; ext = Path(filename).suffix.lower()
    types = {'.png':('image/png',data.startswith(b'\x89PNG\r\n\x1a\n')),'.jpg':('image/jpeg',data.startswith(b'\xff\xd8\xff')),'.jpeg':('image/jpeg',data.startswith(b'\xff\xd8\xff')),'.webp':('image/webp',data.startswith(b'RIFF') and data[8:12] == b'WEBP'),'.pdf':('application/pdf',data.startswith(b'%PDF-'))}
    if ext not in types or not types[ext][1]: fail(415,'file_type','Use a valid PNG, JPEG, WEBP or PDF.')
    digest = hashlib.sha256(data).hexdigest()
    previous = db.scalar(select(m.EnquiryAttachment).where(m.EnquiryAttachment.enquiry_id == row.id,m.EnquiryAttachment.sha256 == digest))
    if previous: return v.enquiry_output(db,row,user)
    count = db.scalar(select(func.count()).select_from(m.EnquiryAttachment).where(m.EnquiryAttachment.enquiry_id == row.id))
    if count >= 5: fail(422,'attachment_limit','An enquiry supports up to five attachments.')
    storage = get_settings().upload_dir; storage.mkdir(parents=True,exist_ok=True); key = uuid.uuid4().hex; target = storage/key; target.write_bytes(data)
    try:
        db.add(m.EnquiryAttachment(company_id=user.company_id,enquiry_id=row.id,filename=filename,content_type=types[ext][0],size_bytes=len(data),storage_key=key,sha256=digest)); row.version += 1; db.flush()
        audit(db,user,request.state.request_id,'commerce.enquiry.file_uploaded','packaging-enquiry',row.id,after={'sha256':digest,'filename':filename}); db.commit()
    except Exception: target.unlink(missing_ok=True); raise
    return v.enquiry_output(db,row,user)

@router.get('/portal/enquiries/{ident}/files/{file_id}')
def download(ident:uuid.UUID,file_id:uuid.UUID,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    row = v.own_enquiry(db,user,ident); item = company_record(db,m.EnquiryAttachment,file_id,user.company_id)
    if item.enquiry_id != row.id: fail(404,'file_unavailable','This file belongs to another enquiry.')
    return stored_file(item)

@router.get('/commerce/admin/enquiries/{ident}/files/{file_id}')
def admin_download(ident:uuid.UUID,file_id:uuid.UUID,user:User=Depends(require_permission('commerce.enquiries.manage')),db:Session=Depends(get_db)):
    company_record(db,m.PackagingEnquiry,ident,user.company_id); item = company_record(db,m.EnquiryAttachment,file_id,user.company_id)
    if item.enquiry_id != ident: fail(404,'file_unavailable','This file belongs to another enquiry.')
    return stored_file(item)


@router.post('/portal/price')
def price(data:s.CartLine,user:User=Depends(customer_user),db:Session=Depends(get_db)):
    db.execute(select(Company.id).where(Company.id == user.company_id).with_for_update(read=True)).scalar_one()
    _,subject,_ = v.identity(db,user,ordering=True)
    product = v.published(db,user.company_id,data.product_id)
    if data.uom_id and data.uom_id != product.sales_uom_id: fail(422,'sales_uom_required','Use the product sales UOM.')
    from app.pricing.engine import calculate_basket
    from app.pricing.schemas import BasketInput
    return v.public_price(calculate_basket(db,BasketInput(customer_id=subject.id,channel='ecommerce',lines=[data.model_dump()]),user))


@router.get('/commerce/admin/quotations')
def quotations(customer_id:uuid.UUID,q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),include:uuid.UUID|None=None,user:User=Depends(require_permission('commerce.enquiries.manage')),db:Session=Depends(get_db)):
    company_record(db,master.Customer,customer_id,user.company_id)
    stmt = select(sales.Quotation).where(sales.Quotation.company_id == user.company_id,sales.Quotation.customer_id == customer_id,sales.Quotation.status == 'approved')
    stmt = stmt.where(sales.Quotation.id == include) if include else stmt.where(sales.Quotation.code.icontains(q,autoescape=True)).order_by(sales.Quotation.updated_at.desc()).offset((page-1)*50).limit(50)
    rows = db.scalars(stmt)
    return [{'id':row.id,'code':row.code,'name':row.code} for row in rows]



@router.get('/commerce/admin/waiting-orders')
def waiting_orders(warehouse_id:uuid.UUID,user=Depends(require_permission('wms.reserve')),db:Session=Depends(get_db)):
    from .waiting import queue
    company_record(db,master.Warehouse,warehouse_id,user.company_id)
    return queue(db,user,warehouse_id)

class AllocateWaiting(s.SalesCommand):
    warehouse_id:uuid.UUID

@router.post('/commerce/admin/allocate-waiting')
def allocate_waiting(data:AllocateWaiting,request:Request,user=Depends(require_permission('wms.reserve')),db:Session=Depends(get_db)):
    from .waiting import allocate
    def execute():
        company_record(db,master.Warehouse,data.warehouse_id,user.company_id)
        return allocate(db,user,data.warehouse_id,data.command_id)
    return c.command(db,user,request.state.request_id,'commerce.allocate-waiting',data,execute)

@router.post('/portal/orders/{ident}/cancel')
def cancel_customer_order(ident:uuid.UUID,data:ss.CancelCommand,request:Request,user=Depends(customer_user),db:Session=Depends(get_db)):
    def execute():
        _,subject,_=v.identity(db,user)
        row=v.own_order(db,user,subject,ident)
        if row.source!='ecommerce' or row.status not in ('draft','confirmed','credit_approved'):fail(409,'customer_cancellation_state','Contact customer service for allocated, dispatched or delivered order changes.')
        from app.sales.documents import cancel_order
        cancel_order(db,row,data,user,customer_checkout=True)
        from .waiting import notify_change
        notify_change(db,row,'cancelled')
        from app.work.service import resolve_integration_task
        resolve_integration_task(db,user,'backorder:'+str(row.id))
        from app.wms.service import refresh_requirements
        for site in (row.fulfilment or {}).get('warehouse_ids',[]):refresh_requirements(db,user,uuid.UUID(site))
        return v.order_output(db,row)
    return c.command(db,user,request.state.request_id,'commerce.cancel.'+str(ident),data,execute)

@router.post('/commerce/admin/orders/{ident}/schedule')
def schedule_customer_order(ident:uuid.UUID,data:s.FulfilmentSchedule,request:Request,user=Depends(require_permission('sales.write')),db:Session=Depends(get_db)):
    def execute():
        row=c.document(db,sales.SalesOrder,ident,user);check_version(row,data.version)
        if row.source!='ecommerce' or row.status not in ('confirmed','credit_approved','allocated','picking','packed'):fail(409,'schedule_state','Only an open storefront fulfilment commitment can be rescheduled.')
        if len(data.note.strip())<5:fail(422,'schedule_reason','Record why the dispatch estimate changed.')
        if data.expected_dispatch_date and data.expected_dispatch_date<c.today(db,user):fail(422,'schedule_date','The new estimate cannot be in the past.')
        previous=(row.fulfilment or {}).get('expected_dispatch_date');expected=data.expected_dispatch_date.isoformat() if data.expected_dispatch_date else None
        row.fulfilment={**row.fulfilment,'expected_dispatch_date':expected,'schedule_note':data.note,'schedule_updated_at':__import__('app.db.models',fromlist=['utcnow']).utcnow().isoformat()};row.version+=1
        c.event(db,user,'order.dispatch_estimate_changed',order=row,note=data.note,details={'before':previous,'after':expected,'estimate_only':True})
        db.flush()
        from .waiting import notify_change
        notify_change(db,row,'dispatch_estimate_changed')
        return v.order_output(db,row)
    return c.command(db,user,request.state.request_id,'commerce.schedule.'+str(ident),data,execute)
