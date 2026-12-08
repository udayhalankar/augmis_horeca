"""Customer-facing orchestration. Orders/pricing stay in their canonical services."""
import hashlib
import hmac
import uuid
from datetime import date
from decimal import Decimal
from sqlalchemy import func, or_, and_, select
from app.admin.models import CompanySettings
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import Company, User, utcnow
from app.masters import models as master
from app.masters.service import check_version, company_record
from app.pricing.engine import calculate_basket
from app.pricing.schemas import BasketInput
from app.sales import common as c, documents, models as sales, schemas as ss
from . import models as m, schemas as s


def store_data(db, company_id):
    from .fulfilment import settings as fulfilment_settings
    row = db.get(m.Store, company_id)
    from .schemas import store_config
    return {'slug':row.slug,'title':row.title,'introduction':row.introduction,'is_enabled':row.is_enabled,'version':row.version,'fulfilment':fulfilment_settings(db,company_id),'config':store_config(row.config)} if row else {'slug':f'store-{str(company_id)[:8]}','title':db.get(Company,company_id).name,'introduction':'Foodservice supplies for your business.','is_enabled':False,'version':None,'config':store_config({})}

def store_config_for(db, company_id):
    from .schemas import store_config
    row = db.get(m.Store, company_id)
    return store_config(row.config if row else {})

def public_store(db, slug):
    row = db.scalar(select(m.Store).join(Company,Company.id == m.Store.company_id).where(m.Store.slug == slug,m.Store.is_enabled,Company.is_active))
    if not row: fail(404,'store_unavailable','This storefront is not available. Check its storefront code.')
    return row

def identity(db, user, ordering=False):
    if not c.permitted(user,'commerce.customer'): fail(403,'customer_login_required','Sign in with your business customer account.')
    access = db.scalar(select(m.CustomerAccess).where(m.CustomerAccess.user_id == user.id,m.CustomerAccess.company_id == user.company_id,m.CustomerAccess.is_active))
    if not access: fail(403,'customer_account_unlinked','Your login needs to be linked to a business customer. Contact your account team.')
    customer = company_record(db,master.Customer,access.customer_id,user.company_id)
    store = store_data(db,user.company_id)
    if ordering and (not customer.is_active or customer.status != 'active'): fail(409,'customer_blocked','Ordering is unavailable for this account. Contact your account team.')
    if ordering and not store['is_enabled']: fail(409,'store_closed','Ordering is temporarily unavailable. Your existing orders remain accessible.')
    return access,customer,store

def published(db, company, ident):
    row = company_record(db,master.Product,ident,company)
    if not row.is_active or not row.publish_to_ecommerce or not row.in_catalogue or row.catalogue_status!='approved' or not row.sales_eligible or row.item_type!='stock_goods' or not db.get(master.Uom,row.sales_uom_id).is_active: fail(404,'product_unavailable','This product is not available in the catalogue.')
    return row

def catalogue(db, store, q='', category=None, page=1, filters=None):
    from .catalog import catalogue as merchandised
    return merchandised(db, store, q, category, page, filters)

def stock_availability(db,product,supply=None):
    from .fulfilment import availability
    return availability(db,product,public=True,supply=supply)

def me(db,user):
    _,subject,store = identity(db,user)
    term = db.get(master.PaymentTerm,subject.payment_term_id) if subject.payment_term_id else None
    return c.encode({'customer':{'id':subject.id,'code':subject.code,'name':subject.name,'legal_name':subject.legal_name,'gstin':subject.gstin,
        'status':subject.status,'is_active':subject.is_active,'billing_address':subject.billing_address},'store':store,
        'addresses':[{'id':row.id,'label':row.label,'address':row.address} for row in subject.delivery_addresses if row.is_active],
        'payment_terms':{'id':term.id,'name':term.name,'days':term.days} if term else None})

def cart_row(db,user,subject):
    row = db.scalar(select(m.Cart).where(m.Cart.company_id == user.company_id,m.Cart.user_id == user.id))
    if row and row.customer_id != subject.id: fail(409,'cart_account_changed','Reload this account before ordering.')
    return row

def cart_output(row): return c.encode({'id':row.id if row else None,'version':row.version if row else None,'lines':row.lines if row else []})

def save_cart(db,user,data):
    _,subject,_ = identity(db,user,ordering=True); row = cart_row(db,user,subject)
    if row: check_version(row,data.version); row.version += 1
    elif data.version is not None: fail(409,'cart_conflict','Reload the current cart before editing.')
    else: row = m.Cart(company_id=user.company_id,user_id=user.id,customer_id=subject.id); db.add(row)
    unique = set()
    for line in data.lines:
        product = published(db,user.company_id,line.product_id)
        if line.uom_id and line.uom_id != product.sales_uom_id: fail(422,'sales_uom_required','Catalogue orders use the product sales UOM.')
        key = (product.id,line.bundle.ref if line.bundle else None)
        if key in unique: fail(422,'duplicate_cart_product','Combine quantities for the same product in one cart line.')
        if line.bundle: _bundle_member(db,user.company_id,line.bundle.id,product.id)
        unique.add(key)
    row.lines = [line.model_dump(mode='json') for line in data.lines]; db.flush(); return cart_output(row)

def _bundle_member(db,company,bundle_id,product_id):
    family = db.get(master.ProductFamily,bundle_id)
    web = (family.web or {}) if family and family.company_id == company and family.is_active else {}
    if web.get('kind') != 'bundle' or not any(str(i.get('product_id')) == str(product_id) for o in web.get('bundle_options',[]) for i in o.get('items',[])):
        fail(422,'bundle_unavailable','This bundle changed. Remove it from the cart and configure it again.')

def plain(lines):
    """Pricing, stock planning and the Sales Order use one line per product; bundle components merge with the same product."""
    merged = {}
    for line in lines:
        key = (str(line['product_id']),str(line.get('uom_id') or ''))
        if key in merged: merged[key]['quantity'] = str(Decimal(str(merged[key]['quantity']))+Decimal(str(line['quantity'])))
        else: merged[key] = {'product_id':line['product_id'],'quantity':str(line['quantity']),'uom_id':line.get('uom_id')}
    return list(merged.values())

def bundle_note(lines):
    names = {}
    for line in lines:
        if line.get('bundle'): names.setdefault(line['bundle']['ref'],line['bundle']['name'])
    return ('Storefront bundles: '+'; '.join(names.values())) if names else ''

SAFE_LINE = ('product_id','product_code','product_name','uom_id','uom_code','quantity','base_unit_price','final_unit_price','gross_amount','discount_amount','discount_percent','net_amount','tax_rate','tax_amount','line_total')
def public_price(basket):
    raw = c.encode(basket)
    return {**{key:raw[key] for key in ('currency','gross_amount','discount_amount','net_amount','tax_amount','total_before_delivery','minimum_order','minimum_order_met','free_delivery_eligible')},
        'lines':[{key:line[key] for key in SAFE_LINE} for line in raw['lines']], 'requires_review':raw['approval_required']}

def priced_cart(db,user,subject,row):
    if not row or not row.lines: fail(422,'cart_empty','Add products to your cart before requesting current prices.')
    for line in row.lines: published(db,user.company_id,uuid.UUID(line['product_id']))
    return calculate_basket(db,BasketInput(customer_id=subject.id,channel='ecommerce',lines=plain(row.lines)),user)

def price_token(db,user,subject,row,basket):
    payload = {'cart':row.id,'version':row.version,'customer':subject.id,'customer_version':subject.version,'store':store_data(db,user.company_id)['version'],
        'day':c.today(db,user),'pricing':c.commercial_fingerprint(basket),'fulfilment':__import__('app.commerce.fulfilment',fromlist=['plan']).plan(db,user.company_id,plain(row.lines))}
    return hmac.new(get_settings().jwt_secret.encode(),c.digest(payload).encode(),hashlib.sha256).hexdigest()

def quote_cart(db,user):
    _,subject,_ = identity(db,user,ordering=True); row = cart_row(db,user,subject); basket = priced_cart(db,user,subject,row)
    return {'cart':cart_output(row),'pricing':public_price(basket),'quote_token':price_token(db,user,subject,row,basket),'delivery_charge':'0','delivery_note':'Delivery scheduling is confirmed by your account team.','fulfilment':__import__('app.commerce.fulfilment',fromlist=['plan']).plan(db,user.company_id,plain(row.lines))}

def visible_orders():
    return or_(sales.SalesOrder.confirmed_at.is_not(None), and_(sales.SalesOrder.source == "ecommerce",sales.SalesOrder.commercial_status.in_(["pending","approved","rejected"])))

def own_order(db,user,subject,ident):
    row = db.scalar(select(sales.SalesOrder).where(sales.SalesOrder.id == ident,sales.SalesOrder.company_id == user.company_id,sales.SalesOrder.customer_id == subject.id,visible_orders()))
    if not row: fail(404,'order_unavailable','This order is not available in your account.')
    return row

def order_output(db,row):
    from app.logistics.models import Delivery
    delivery = db.scalar(select(Delivery).where(Delivery.company_id==row.company_id,Delivery.order_id==row.id,Delivery.status!='cancelled'))
    snapshot = row.snapshot
    events = list(db.scalars(select(sales.SalesEvent).where(sales.SalesEvent.company_id == row.company_id,sales.SalesEvent.order_id == row.id,
        sales.SalesEvent.action.in_(['order.confirmed','order.credit_checked','order.allocated','order.picking','order.packed','order.dispatched','order.delivered','order.closed','order.cancelled'])).order_by(sales.SalesEvent.created_at)))
    return c.encode({'id':row.id,'code':row.code,'status':row.status,'commercial_status':('changes_requested' if row.commercial_status == 'rejected' else 'awaiting_review') if row.status == 'draft' else 'accepted',
        'credit_status':'account_review' if row.credit_status == 'hold' else 'released' if row.status not in ('draft','confirmed','cancelled') else 'pending',
        'customer_reference':row.input_data.get('customer_reference',''),'created_at':row.created_at,'confirmed_at':row.confirmed_at,
        'delivery':snapshot['delivery'],'payment_terms':{'name':snapshot['terms']['name'],'days':snapshot['terms']['days']},
        'pricing':public_price(snapshot['pricing']),'total_amount':snapshot['total_amount'],'currency':row.currency,
        'fulfilment':__import__('app.commerce.fulfilment',fromlist=['progress']).progress(db,row),'version':row.version,
        'timeline':[{'stage':e.action.split('.')[-1],'at':e.created_at} for e in events], 'invoices':portal_invoices(db,row), 'invoices_available':finance_active(db,row.company_id),
        'delivery_status':delivery.status if delivery else 'delivered' if row.status in ('delivered','closed') else 'in_transit' if row.status == 'dispatched' else 'cancelled' if row.status == 'cancelled' else 'not_dispatched'})

def checkout(db,user,data):
    _,subject,_ = identity(db,user,ordering=True); row = cart_row(db,user,subject)
    if not row: fail(409,'cart_conflict','Reload your cart before checkout.')
    check_version(row,data.version); basket = priced_cart(db,user,subject,row)
    if not hmac.compare_digest(data.quote_token,price_token(db,user,subject,row,basket)): fail(409,'price_changed','Prices or account terms changed. Refresh cart prices and review them before placing the order.')
    from .fulfilment import plan
    fulfilment=plan(db,user.company_id,plain(row.lines))
    if fulfilment['requires_acknowledgement'] and not data.accept_backorder:fail(422,'backorder_acknowledgement','Review and accept the unavailable quantities and uncertain lead times before checkout.')
    if not subject.payment_term_id: fail(409,'payment_terms_required','Your account needs agreed payment terms. Contact your account team.')
    rules = store_config_for(db,user.company_id)['checkout']
    if data.delivery_method not in rules['delivery_methods']: fail(422,'delivery_method_unavailable',f"{data.delivery_method.title()} is not offered by this storefront.")
    if rules['require_reference'] and not data.customer_reference.strip(): fail(422,'reference_required',f"Enter your {rules['reference_label']}.")
    if data.delivery_date and rules['min_lead_days'] and (data.delivery_date - c.today(db,user)).days < rules['min_lead_days']: fail(422,'delivery_date_too_soon',f"Choose a delivery date at least {rules['min_lead_days']} day(s) from today.")
    if not rules['allow_notes']: data = data.model_copy(update={'notes':''})
    payload = ss.OrderInput(command_id=data.command_id,customer_id=subject.id,source='ecommerce',source_reference=f'cart-{row.id}-v{row.version}',
        payment_term_id=subject.payment_term_id,delivery_method=data.delivery_method,delivery_address_id=data.delivery_address_id,delivery_date=data.delivery_date,
        customer_reference=data.customer_reference,notes='\n'.join(x for x in (data.notes,bundle_note(row.lines)) if x)[:5000],lines=plain(row.lines))
    created = documents.create_order(db,payload,user,customer_checkout=True); order = db.get(sales.SalesOrder,uuid.UUID(created['id']))
    order.fulfilment=c.encode(fulfilment)
    action = ss.VersionCommand(command_id=data.command_id,version=order.version,note='Business customer checkout')
    if order.snapshot['approval_required']: documents.submit_order(db,order,action,user,customer_checkout=True)
    else:
        documents.confirm_order(db,order,action,user,customer_checkout=True)
        documents.release_credit(db,order,ss.VersionCommand(command_id=data.command_id,version=order.version,note='Checkout credit check'),user)
    from .waiting import notify_change
    notify_change(db,order,'submitted')
    if fulfilment['requires_acknowledgement']:
        from app.work.service import integration_task
        from app.wms.service import refresh_requirements
        from app.db.models import User
        actor=db.get(User,order.executive_id)
        integration_task(db,actor,'backorder:'+str(order.id),'Waiting customer order: '+order.code,'Review warehouse routing, usable stock, uncovered demand and incoming supply.','/wms','wms.reserve')
        sites=fulfilment['warehouse_ids']
        if not sites:sites=[str(v) for v in db.scalars(select(master.Warehouse.id).where(master.Warehouse.company_id==user.company_id,master.Warehouse.is_active))]
        if sites:refresh_requirements(db,actor,uuid.UUID(sites[0]))
    row.lines = []; row.version += 1; db.flush(); return order_output(db,order)

def reorder(db,user,ident,version):
    _,subject,_ = identity(db,user,ordering=True); old = own_order(db,user,subject,ident)
    if not store_config_for(db,user.company_id)['features']['reorder']: fail(409,'reorder_disabled','Reorder is not available on this storefront.')
    if old.status in ('draft','cancelled'): fail(409,'order_not_repeatable','Choose a confirmed, non-cancelled order to reorder.')
    cart = cart_row(db,user,subject)
    if cart: check_version(cart,version)
    elif version is not None: fail(409,'cart_conflict','Reload your cart.')
    quantities = {}
    for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id == user.company_id,sales.OrderLine.order_id == old.id)):
        product = published(db,user.company_id,line.product_id)
        if product.sales_uom_id != line.uom_id: fail(409,'reorder_uom_changed','A product sales unit changed. Add its current catalogue unit instead.')
        quantities[product.id] = quantities.get(product.id,Decimal(0))+Decimal(str(line.quantity))
    return save_cart(db,user,s.CartInput(command_id=uuid.uuid4(),version=version,lines=[{'product_id':key,'quantity':qty} for key,qty in quantities.items()]))

def account(db,user):
    from app.finance import models as fm
    if db.get(fm.Control,user.company_id):
        from app.finance.reports import customer_position
        from app.finance.portal import customer_invoices
        _,subject,_=identity(db,user);position=customer_position(db,user,subject.id);invoices=customer_invoices(db,user,subject.id)
        return c.encode({'credit_limit':subject.credit_limit,'currency':db.get(fm.Control,user.company_id).currency,'outstanding':position['outstanding'],'overdue':position['overdue'],'verified_as_of':position['as_of_date'],'balance_current':True,'invoices':invoices,'invoices_available':True,'outstanding_invoice_count':sum(row['kind']=='customer_invoice' and __import__('decimal').Decimal(row['outstanding'])>0 for row in invoices),'statement_scope':'finance_ledger'})
    _,subject,_ = identity(db,user)
    position = db.scalar(select(sales.CreditPosition).where(sales.CreditPosition.company_id == user.company_id,sales.CreditPosition.customer_id == subject.id))
    settings = db.get(CompanySettings,user.company_id)
    return c.encode({'credit_limit':subject.credit_limit,'currency':settings.currency,'outstanding':position.outstanding if position and position.currency == settings.currency else None,
        'overdue':position.overdue if position and position.currency == settings.currency else None,'verified_as_of':position.as_of_date if position else None,
        'balance_current':bool(position and position.currency == settings.currency and (c.today(db,user)-position.as_of_date).days <= 1),
        'invoices':[],'invoices_available':False,'outstanding_invoice_count':None,'statement_scope':'order_activity_and_verified_balance'})

def enquiry_output(db,item,user):
    offer = None
    if item.quotation_id:
        quote = company_record(db,sales.Quotation,item.quotation_id,user.company_id)
        if quote.customer_id != item.customer_id: fail(409,'quotation_account_mismatch','The linked offer needs review by your account team.')
        if quote.status in ('approved','converted'):
            rev = db.scalar(select(sales.QuotationRevision).where(sales.QuotationRevision.quotation_id == quote.id,sales.QuotationRevision.revision_number == quote.current_revision))
            offer = {'code':quote.code,'revision':quote.current_revision,'valid_until':rev.valid_until,'pricing':public_price(rev.snapshot['pricing']),'delivery':rev.snapshot['delivery'],'total_amount':rev.snapshot['total_amount'],'currency':rev.snapshot['currency']}
    files = db.scalars(select(m.EnquiryAttachment).where(m.EnquiryAttachment.company_id == user.company_id,m.EnquiryAttachment.enquiry_id == item.id))
    return c.encode({'id':item.id,'version':item.version,'customer_id':item.customer_id,'customer_name':company_record(db,master.Customer,item.customer_id,user.company_id).name,
        'product_id':item.product_id,'title':item.title,'branding_requirements':item.branding_requirements,'quantity':item.quantity,'unit':item.unit,'needed_by':item.needed_by,
        'status':item.status,'response':item.response,'quotation_id':item.quotation_id,'offer':offer,'created_at':item.created_at,
        'files':[{'id':f.id,'filename':f.filename,'content_type':f.content_type,'size_bytes':f.size_bytes} for f in files]})

def own_enquiry(db,user,ident):
    _,subject,_ = identity(db,user)
    item = company_record(db,m.PackagingEnquiry,ident,user.company_id)
    if item.customer_id != subject.id: fail(404,'enquiry_unavailable','This enquiry is not available in your account.')
    return item





def finance_active(db,company_id):
    from app.finance.models import Control
    return bool(db.get(Control,company_id))

def portal_invoices(db,row):
    if not finance_active(db,row.company_id):return []
    from app.finance.portal import customer_invoices
    from types import SimpleNamespace
    return customer_invoices(db,SimpleNamespace(company_id=row.company_id),row.customer_id,row.id)
