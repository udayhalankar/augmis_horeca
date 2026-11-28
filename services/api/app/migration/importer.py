"""Code-based, company-scoped imports through the existing domain services."""
import csv,io,json,uuid,secrets,hashlib
from decimal import Decimal as D
from datetime import date
from types import SimpleNamespace
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User,Role
from app.masters import service as ms,models as master
from app.masters.registry import BY_KEY
from app.sales import common as c
from app.pricing.registry import BY_KEY as PRICING
from app.pricing.configuration import save_rule
from app.crm.registry import BY_KEY as CRM
from app.crm import service as crm
from .unit import Unit
from . import models as m
OPENINGS={'opening-stock','opening-ar','opening-ap'}
RESOURCES=[*BY_KEY,*PRICING,'prospects','roles','users',*sorted(OPENINGS)]
ALIASES={'sales_executive_email':'sales_executive_id','executive_email':'executive_id','user_email':'user_id','customer_code':'customer_id','supplier_code':'supplier_id','product_code':'product_id','price_list_code':'price_list_id','uom_code':'uom_id','purchase_uom_code':'purchase_uom_id','sales_uom_code':'sales_uom_id','tax_code':'tax_code_id','category_code':'category_id','subcategory_code':'subcategory_id','parent_code':'parent_id','territory_code':'territory_id','payment_term_code':'payment_term_id','customer_type_code':'customer_type_id','warehouse_code':'warehouse_id','zone_code':'zone_id','rack_code':'rack_id','bin_code':'bin_id','transporter_code':'transporter_id','driver_code':'driver_id'}
TARGETS={'category_id':'product-categories','subcategory_id':'product-categories','parent_id':'product-categories','warehouse_id':'warehouses','zone_id':'zones','rack_id':'racks','bin_id':'bins','transporter_id':'transporters','driver_id':'drivers','customer_id':'customers','supplier_id':'suppliers','product_id':'products','price_list_id':'price-lists','uom_id':'uoms','purchase_uom_id':'uoms','sales_uom_id':'uoms','tax_code_id':'tax-codes','territory_id':'territories','payment_term_id':'payment-terms','customer_type_id':'customer-types'}
JSON_FIELDS={'billing_address','address','delivery_addresses','contacts','commerce_policy','storage_profile','storage','operating_window'}
SENSITIVE={'password','password_hash','bank_account','bank_account_encrypted','bank_account_last4','bank_name','account_holder','ifsc','clear_bank_account'}

def permission(resource):
    return BY_KEY[resource].permission+'.manage' if resource in BY_KEY else 'pricing.manage' if resource in PRICING else 'crm.manage' if resource=='prospects' else 'platform.roles.manage' if resource=='roles' else 'platform.users.manage' if resource=='users' else 'migration.manage'

def authorize(resource,user):
    if resource not in RESOURCES:fail(404,'migration_resource','Unknown migration resource.')
    if not c.permitted(user,permission(resource)):fail(403,'migration_resource_permission','Your role cannot import this resource.')

def lookup(db,model,value,user,label):
    field=model.email if model==User else model.code
    scope=(model.company_id==user.company_id) if model!=Role else ((model.company_id==user.company_id)|(model.company_id.is_(None)))
    row=db.scalar(select(model).where(scope,field==str(value).strip().lower() if model==User else field==str(value).strip()))
    if not row:fail(422,'migration_reference',f'{label}: no existing record matches {value}. Import its supporting master first.')
    if hasattr(row,'is_active') and not row.is_active:fail(422,'migration_inactive_reference',f'{label}: the selected record is inactive.')
    return row

def parse_csv(content):
    if not content or len(content)>10*1024*1024:fail(413,'migration_file_size','Upload a nonempty UTF-8 CSV up to 10 MB.')
    try:reader=csv.DictReader(io.StringIO(content.decode('utf-8-sig')),strict=True);headers=reader.fieldnames
    except (UnicodeError,csv.Error):fail(422,'migration_csv','Use a valid UTF-8 CSV with a header row.')
    if not headers or len(headers)!=len(set(headers)) or any(not h or h!=h.strip() for h in headers):fail(422,'migration_headers','Use unique, nonempty headers without surrounding whitespace.')
    if 'source_key' not in headers:fail(422,'migration_source_key','Every file needs a source_key column containing a stable external identifier.')
    if SENSITIVE & set(headers):fail(422,'migration_sensitive_columns','Passwords and bank credentials must use the existing protected administration forms, not migration CSVs.')
    rows=[]
    try:
        for row in reader:
            if len(rows)>=2000:fail(413,'migration_row_limit','Split files into batches of at most 2,000 rows.')
            if None in row or any(value is None for value in row.values()):
                fail(422,'migration_columns',f'CSV line {reader.line_num}: each row must have the same number of columns as the header. Use empty cells for optional values.')
            rows.append({key:value for key,value in row.items() if value!=''})
    except (UnicodeError,csv.Error):fail(422,'migration_csv','Malformed CSV. Quote fields containing commas or JSON.')
    if not rows:fail(422,'migration_columns','Each row must have the same number of columns as the header.')
    return rows

def resolve(db,resource,raw,user):
    data={k:v for k,v in raw.items() if k!='source_key'}
    if SENSITIVE & set(data):fail(422,'migration_sensitive_columns','Import does not accept passwords or bank credentials.')
    for key in list(data):
        if key in JSON_FIELDS and not (resource=='prospects' and key=='address') and isinstance(data[key],str):
            try:data[key]=json.loads(data[key])
            except ValueError:fail(422,'migration_json',f'{key}: use valid JSON.')
        if key in ALIASES:
            target=ALIASES[key];value=data.pop(key)
            if target in data:fail(422,'migration_reference_conflict',f'Use {key}, not both a code and an internal ID.')
            model=User if target in ('sales_executive_id','executive_id','user_id') else BY_KEY[TARGETS[target]].model
            data[target]=lookup(db,model,value,user,key).id
        elif key.endswith('_id') or key.endswith('_ids'):
            fail(422,'migration_internal_id','Use documented business-code/email columns instead of internal record IDs.')
    if 'supplied_category_codes' in data:
        data['supplied_category_ids']=[lookup(db,master.SupplierCategory,v,user,'supplied_category_codes').id for v in str(data.pop('supplied_category_codes')).split('|') if v]
    if resource=='users':
        roles=[lookup(db,Role,v,user,'role_codes').id for v in str(data.pop('role_codes','')).split('|') if v]
        if not roles:fail(422,'migration_roles','Assign at least one existing role code.')
        data['role_ids']=roles;data['password']=secrets.token_urlsafe(28)
    if resource=='roles':data['permissions']=[v for v in str(data.pop('permission_codes','')).split('|') if v]
    return data

def opening(db,resource,data,user):
    common={'product_id','bin_id','quantity','unit_cost','bucket','note'} if resource=='opening-stock' else {'reference','issued_on','due_on','amount','customer_id' if resource=='opening-ar' else 'supplier_id','note'}
    if set(data)-common:fail(422,'migration_opening_fields','Unknown opening columns: '+', '.join(sorted(set(data)-common)))
    if resource=='opening-stock':
        if not {'product_id','bin_id','quantity','unit_cost'}<=set(data):fail(422,'migration_stock_fields','Product, bin, quantity and unit cost are required.')
        p=ms.company_record(db,master.Product,data['product_id'],user.company_id);b=ms.company_record(db,master.Bin,data['bin_id'],user.company_id)
        q=D(str(data['quantity']));cost=D(str(data['unit_cost']));bucket=data.get('bucket','available')
        if not q.is_finite() or not cost.is_finite() or q<=0 or cost<0 or q>D('999999999999') or cost>D('999999999999'):fail(422,'migration_stock_amount','Use positive finite quantities and nonnegative supported unit costs.')
        uom=ms.company_record(db,master.Uom,p.uom_id,user.company_id)
        if q!=q.quantize(D(1).scaleb(-uom.decimal_places)):fail(422,'migration_stock_precision','Quantity must use the product base UOM precision.')
        if cost!=p.standard_cost:fail(422,'migration_stock_cost','Opening unit cost must equal the product standard cost used by Finance. Reconcile product costs first.')
        if bucket not in ('available','hold','damage') or b.area_type!= {'available':'storage','hold':'hold','damage':'damage'}.get(bucket):fail(422,'migration_stock_bin','Use a storage bin for available stock, hold bin for hold, or damage bin for damaged stock.')
        return c.encode({**data,'quantity':q,'unit_cost':cost,'bucket':bucket,'value':(q*cost).quantize(D('.01'))})
    party='customer_id' if resource=='opening-ar' else 'supplier_id'
    if not {party,'reference','issued_on','due_on','amount'}<=set(data):fail(422,'migration_invoice_fields','Party code, original invoice reference, issue date, due date and outstanding amount are required.')
    amount=D(str(data['amount']));issued=date.fromisoformat(str(data['issued_on']));due=date.fromisoformat(str(data['due_on']))
    if not amount.is_finite() or amount<=0 or amount>D('999999999999') or amount!=amount.quantize(D('.01')):fail(422,'migration_opening_amount','Use a positive outstanding amount with two decimal places.')
    if due<issued:fail(422,'migration_due_date','Due date cannot precede the original invoice date.')
    return c.encode({**data,'issued_on':issued,'due_on':due,'amount':amount})

def apply(db,resource,raw,user,request_id):
    authorize(resource,user);data=resolve(db,resource,raw,user)
    if resource in OPENINGS:return None,opening(db,resource,data,user)
    unit=Unit(db)
    if resource in BY_KEY:
        r=BY_KEY[resource];payload=r.schema(**data)
        existing=db.scalar(select(r.model).where(r.model.company_id==user.company_id,r.model.code==payload.code)) if payload.code else None
        if existing:
            current=c.encode(ms.values(r,existing,user));wanted=c.encode(payload.model_dump())
            if any(current.get(k)!=wanted.get(k) for k in data):fail(409,'migration_existing_code','This code already exists with different values. Correct the existing master through its audited edit form.')
            return existing.id,{'action':'reuse','code':existing.code}
        out=ms.save(unit,r,payload,user,request_id);return uuid.UUID(str(out['id'])),{'action':'create','code':out['values']['code']}
    if resource in PRICING:
        r=PRICING[resource];out=save_rule(unit,r,r.schema(**data),user,request_id);return uuid.UUID(str(out['id'])),{'action':'create'}
    if resource=='prospects':
        r=CRM['prospects'];payload=r.schema(**data)
        matches=crm.duplicates(db,payload,user)
        if matches:
            existing=matches[0]
            if all(c.encode(getattr(existing,k,None))==c.encode(getattr(payload,k)) for k in data):return existing.id,{'action':'reuse'}
            fail(409,'migration_duplicate_prospect','A matching prospect exists with different details. Review the existing prospect.')
        out=crm.save(unit,r,payload,user,request_id,commit=False);return uuid.UUID(str(out['id'])),{'action':'create'}
    from app.admin import routes as admin,schemas as schema
    request=SimpleNamespace(state=SimpleNamespace(request_id=request_id))
    if resource=='roles':out=admin.save_role(unit,schema.RoleInput(**data),user,request)
    else:
        if db.scalar(select(User.id).where(User.email==str(data.get('email','')).lower())):fail(409,'migration_existing_user','A login with this email already exists; use its administration form for changes.')
        out=admin.save_user(unit,schema.UserInput(**data),user,request)
    return uuid.UUID(str(out['id'])),{'action':'create','initial_password':'Set through Administration before first login'}

def issue(exc):
    if isinstance(exc,HTTPException):return (exc.detail if isinstance(exc.detail,str) else exc.detail.get('message','Validation failed.'))
    if isinstance(exc,ValidationError):return '; '.join('.'.join(str(p) for p in e['loc'])+': '+e['msg'] for e in exc.errors())
    if isinstance(exc,(ValueError,ArithmeticError)):return str(exc)[:500]
    raise exc
