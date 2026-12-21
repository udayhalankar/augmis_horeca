import hashlib
import uuid
from decimal import Decimal

from cryptography.fernet import Fernet, InvalidToken
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.admin.models import CompanySettings, DocumentSequence
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import AuditEvent, Company, User
from app.services.access import permission_codes
from . import models as m
from .registry import BY_KEY, RESOURCES

DOCUMENT_TYPES = {'CUSTOMER': 'CUS', 'SUPPLIER': 'SUP', 'QUOTATION': 'QT', 'SO': 'SO', 'RFQ': 'RFQ',
                  'PO': 'PO', 'GRN': 'GRN', 'DELIVERY': 'DN', 'INVOICE': 'INV', 'RECEIPT': 'RCPT',
                  'RMA': 'RMA', 'CREDIT_NOTE': 'CN'}


def ensure_sequence(db, company_id, doc_type, prefix):
    db.execute(insert(DocumentSequence).values(id=uuid.uuid4(), company_id=company_id,
        document_type=doc_type, prefix=prefix + '-', padding=5, next_value=1, version=1, is_active=True)
        .on_conflict_do_nothing(constraint='uq_sequence_company_type'))


def allocate_number(db, company_id, doc_type, prefix=None):
    """Called within the business transaction; rollback also rolls back the allocation."""
    ensure_sequence(db, company_id, doc_type, prefix or DOCUMENT_TYPES.get(doc_type, doc_type))
    seq = db.scalar(select(DocumentSequence).where(DocumentSequence.company_id == company_id,
        DocumentSequence.document_type == doc_type).with_for_update().execution_options(populate_existing=True))
    if not seq.is_active:
        fail(409, 'sequence_inactive', 'This numbering sequence is inactive.')
    value = f'{seq.prefix}{seq.next_value:0{seq.padding}d}'
    if len(value) > 60:
        fail(409, 'sequence_exhausted', 'The generated code exceeds 60 characters.')
    seq.next_value += 1
    seq.version += 1
    db.flush()
    return value


def seed_company(db, company_id):
    db.execute(insert(CompanySettings).values(company_id=company_id, legal_name='', gstin='', pan='', address={},
        phone='', email='', currency='INR', timezone='Asia/Kolkata', gst_enabled=True, state_code='',
        tax_rounding_places=2, version=1).on_conflict_do_nothing())
    for doc_type, prefix in DOCUMENT_TYPES.items():
        ensure_sequence(db, company_id, doc_type, prefix)
    for resource in RESOURCES:
        if resource.key not in ('customers', 'suppliers'):
            ensure_sequence(db, company_id, resource.key.upper().replace('-', '_'), resource.prefix)
    defaults = {
        'uoms': [('EA', 'Each', {}), ('CTN', 'Carton', {}), ('KG', 'Kilogram', {'decimal_places': 3}), ('L', 'Litre', {'decimal_places': 3})],
        'customer-types': [(code.upper(), code.title(), {}) for code in ('restaurant', 'cafe', 'hotel', 'caterer')],
        'payment-terms': [('ADVANCE', 'Advance payment', {'days': 0}), ('COD', 'Cash on delivery', {'days': 0})] +
            [(f'NET{d}', f'Net {d} days', {'days': d}) for d in (7, 15, 30)],
        'price-lists': [('STANDARD', 'Standard price list', {'currency': 'INR'})],
    }
    for key, rows in defaults.items():
        model = BY_KEY[key].model
        for code, name, extras in rows:
            db.execute(insert(model).values(id=uuid.uuid4(), company_id=company_id, code=code, name=name,
                **extras).on_conflict_do_nothing(constraint=f'uq_{model.__tablename__}_company_code'))
    db.flush()
    from app.pricing.seed import seed_pricing
    seed_pricing(db, company_id)


def audit(db, user, request_id, action, entity, entity_id, before=None, after=None):
    def redact(value):
        if not value:
            return value
        return {k: ('[redacted]' if any(s in k for s in ('password', 'bank_account', 'bank_name', 'account_holder', 'ifsc')) else v)
                for k, v in value.items()}
    db.add(AuditEvent(company_id=user.company_id, actor_id=user.id, request_id=request_id, action=action,
        entity_type=entity, entity_id=str(entity_id), before_data=jsonable_encoder(redact(before), custom_encoder={Decimal: str}),
        after_data=jsonable_encoder(redact(after), custom_encoder={Decimal: str})))


def company_record(db, model, record_id, company_id, lock=False):
    query = select(model).where(model.id == record_id, model.company_id == company_id)
    if lock:
        query = query.with_for_update(of=model).execution_options(populate_existing=True)
    item = db.scalar(query)
    if not item:
        fail(404, 'record_not_found', 'This record does not exist in your company.')
    return item


def check_version(item, version):
    if version is None or version != item.version:
        fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')


def values(resource, item, user, reveal=False):
    data = {field: getattr(item, field) for field in resource.schema.model_fields if hasattr(item, field)}
    if resource.key == 'customers':
        data['delivery_addresses'] = [{k: getattr(a, k) for k in ('id', 'label', 'address', 'is_primary', 'is_active')} for a in item.delivery_addresses if a.is_active]
        data['contacts'] = [{k: getattr(c, k) for k in ('id', 'name', 'designation', 'phone', 'email', 'is_primary', 'is_active')} for c in item.contacts if c.is_active]
    if resource.key == 'suppliers':
        data['supplied_category_ids'] = [c.id for c in item.supplied_categories]
        data['bank_account'] = None
        data['clear_bank_account'] = False
        if 'masters.supplier_bank.view' not in permission_codes(user):
            for key in ('bank_name', 'account_holder', 'ifsc'):
                data[key] = ''
        elif reveal and item.bank_account_encrypted:
            try:
                data['bank_account'] = cipher().decrypt(item.bank_account_encrypted.encode()).decode()
            except InvalidToken:
                fail(503, 'bank_decryption_failed', 'The stored account cannot be read with the configured encryption key.')
    return data


def output(resource, item, user):
    return {'id': item.id, 'values': values(resource, item, user), 'created_at': item.created_at,
        'updated_at': item.updated_at, 'bank_account_masked':
        ('••••' + item.bank_account_last4 if item.bank_account_last4 else '')
        if resource.key == 'suppliers' and 'masters.supplier_bank.view' in permission_codes(user) else None}


def cipher():
    key = get_settings().data_encryption_key
    if not key:
        fail(503, 'encryption_not_configured', 'Supplier bank storage is not configured.')
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        fail(503, 'encryption_not_configured', 'Supplier bank storage needs a valid encryption key.')


def validate_references(db, resource, data, user, item=None):
    from app.operations.locations import selected
    def validate_locations(value):
        if isinstance(value, dict):
            if value.get('location_id'): selected(db,user,value['location_id'])
            for child in value.values():validate_locations(child)
        elif isinstance(value,list):
            for child in value:validate_locations(child)
    validate_locations(data)
    if resource.key=='bins' and data.get('storage',{}).get('layout_configured'):
        box=data['storage']
        for other in db.scalars(select(m.Bin).where(m.Bin.company_id==user.company_id,m.Bin.warehouse_id==data['warehouse_id'])):
            b=other.storage or {}
            if not b.get('layout_configured') or item and other.id==item.id:continue
            if box['x']<b['x']+b['width'] and b['x']<box['x']+box['width'] and box['y']<b['y']+b['height'] and b['y']<box['y']+box['height']:
                fail(422,'storage_layout_overlap','This layout rectangle overlaps '+other.code+'. Choose a vacant layout position.')
    if resource.key=='bins' and data.get('storage',{}).get('overflow_bin_id'):
        overflow=company_record(db,m.Bin,data['storage']['overflow_bin_id'],user.company_id)
        if overflow.warehouse_id!=data['warehouse_id'] or item and overflow.id==item.id:
            fail(422,'invalid_overflow','Choose another bin in the same warehouse for overflow.')

    for field, definition in resource.schema.model_fields.items():
        extra = definition.json_schema_extra or {}
        target = extra.get('reference')
        ids = data.get(field)
        if not target or not ids:
            continue
        for record_id in ids if isinstance(ids, list) else [ids]:
            model = User if target == 'users' else BY_KEY[target].model
            record = company_record(db, model, record_id, user.company_id)
            old = getattr(item, field, None) if item else None
            if not record.is_active and record_id != old:
                fail(422, 'inactive_reference', f'{field}: select an active record.')
            if field == 'sales_executive_id' and 'crm.write' not in permission_codes(record):
                fail(422, 'invalid_sales_executive', 'Assigned sales executive must have CRM field-work permission.')
    if resource.key=='service-coverage-policies':
        product=company_record(db,m.Product,data['product_id'],user.company_id)
        if product.item_type!='service':fail(422,'service_policy_item','Use an approved canonical service item; stock goods use warehouse replenishment policies.')
    if resource.key == 'products':
        if item and item.item_type!=data['item_type']:
            from app.wms.models import Balance
            from app.procurement.models import Line
            from app.sales.models import OrderLine, QuotationLine
            if any(db.scalar(select(model.id).where(model.product_id==item.id)) for model in (OrderLine,QuotationLine)) or db.scalar(select(Balance.id).where(Balance.product_id==item.id)) or db.scalar(select(Line.id).where(Line.product_id==item.id)):
                fail(409,'item_type_in_use','Transaction history fixes the item stock classification. Create a new canonical item for a different type.')
        if item and item.uom_id != data['uom_id']:
            from app.crm.models import Sample
            if db.scalar(select(Sample.id).where(Sample.company_id == user.company_id, Sample.product_id == item.id)):
                fail(409, 'sample_uom_in_use', 'This product has issued CRM samples. Keep its base UOM to preserve their quantity history.')
        if item:
            from app.pricing.configuration import validate_product_pricing_change
            validate_product_pricing_change(db, item, data, user.company_id)
        if data.get('subcategory_id'):
            sub = company_record(db, m.ProductCategory, data['subcategory_id'], user.company_id)
            if sub.parent_id != data['category_id']:
                fail(422, 'category_mismatch', 'Subcategory must belong to the selected category.')
        if data.get('tax_code_id'):
            tax = company_record(db, m.TaxCode, data['tax_code_id'], user.company_id)
            if tax.gst_rate != data['gst_rate']:
                fail(422, 'tax_mismatch', 'Product GST percentage must match its tax code.')
    if resource.key == 'product-categories' and data.get('parent_id'):
        parent_id, seen = data['parent_id'], set()
        while parent_id:
            if parent_id in seen or (item and parent_id == item.id):
                fail(422, 'category_cycle', 'Category hierarchy cannot contain a cycle.')
            seen.add(parent_id)
            parent_id = company_record(db, m.ProductCategory, parent_id, user.company_id).parent_id
    if resource.key == 'product-categories' and item and data.get('parent_id') != item.parent_id:
        if db.scalar(select(m.Product.id).where(m.Product.subcategory_id == item.id).limit(1)):
            fail(409, 'category_in_use', 'Remove this subcategory from products before moving it to another parent.')
    if resource.key == 'bins':
        zone = company_record(db, m.Zone, data['zone_id'], user.company_id) if data.get('zone_id') else None
        rack = company_record(db, m.Rack, data['rack_id'], user.company_id) if data.get('rack_id') else None
        if rack and (not zone or rack.zone_id != zone.id):
            fail(422, 'warehouse_mismatch', 'Select the rack’s zone.')
        if zone and zone.warehouse_id != data['warehouse_id']:
            fail(422, 'warehouse_mismatch', 'Zone must belong to this warehouse.')
    if resource.key == 'zones' and item and data['warehouse_id'] != item.warehouse_id:
        if db.scalar(select(m.Bin.id).where(m.Bin.zone_id == item.id).limit(1)):
            fail(409, 'hierarchy_in_use', 'A zone with bins cannot be moved to another warehouse.')
    if resource.key == 'racks' and item and data['zone_id'] != item.zone_id:
        if db.scalar(select(m.Bin.id).where(m.Bin.rack_id == item.id).limit(1)):
            fail(409, 'hierarchy_in_use', 'A rack with bins cannot be moved to another zone.')
    if resource.key == 'vehicles':
        q = select(m.Vehicle.id).where(m.Vehicle.company_id == user.company_id,
            m.Vehicle.registration_number == data['registration_number'])
        if item:
            q = q.where(m.Vehicle.id != item.id)
        if db.scalar(q.limit(1)):
            fail(409, 'duplicate_registration', 'A vehicle already uses this registration number.')


def children(db, item, field, submitted, model):
    existing = {c.id: c for c in getattr(item, field)}
    included = set()
    for data in submitted:
        child_id = data.pop('id', None)
        if child_id:
            child = existing.get(child_id)
            if not child:
                fail(422, 'invalid_child', 'An address or contact does not belong to this customer.')
        else:
            child = model(customer_id=item.id)
            getattr(item, field).append(child)
        for key, value in data.items():
            setattr(child, key, value)
        if child_id:
            included.add(child_id)
    for child_id, child in existing.items():
        if child_id not in included:
            child.is_active = False


def save(db, resource, payload, user, request_id, record_id=None):
    with db.no_autoflush:
        return _save(db, resource, payload, user, request_id, record_id)


def _save(db, resource, payload, user, request_id, record_id=None):
    db.scalar(select(Company.id).where(Company.id == user.company_id).with_for_update())
    data = payload.model_dump()
    item = company_record(db, resource.model, record_id, user.company_id, lock=True) if record_id else None
    before = values(resource, item, user) if item else None
    replenish_changed = resource.key in ('products','replenishment-policies')
    if item:
        check_version(item, data.pop('version'))
        if data['code'].upper() != item.code:
            fail(422, 'immutable_code', 'A master code cannot be changed after creation.')
    else:
        data.pop('version', None)
    data['code'] = data['code'].upper()
    if resource.key == 'products' and data.get('catalogue_status') == 'approved' and (not item or item.catalogue_status != 'approved'):
        if 'masters.products.approve' not in permission_codes(user):
            fail(403, 'product_approval_required', 'Only a product approver can approve products for the catalogue. Save it as a draft for approval.')
    if item:
        from app.wms.models import Balance
        from app.procurement.models import Line as PurchaseLine
        if resource.key=='products' and (not data.get('is_active',True) or data.get('catalogue_status')=='blocked' or not data.get('in_catalogue',True)):
            from app.sales.models import SalesOrder,OrderLine
            from app.procurement.models import Document as PurchaseDocument
            sales_open=db.scalar(select(OrderLine.id).join(SalesOrder,SalesOrder.id==OrderLine.order_id).where(OrderLine.company_id==user.company_id,OrderLine.product_id==item.id,SalesOrder.status.notin_(['draft','cancelled','closed','delivered'])).limit(1))
            purchase_open=db.scalar(select(PurchaseLine.id).join(PurchaseDocument,PurchaseDocument.id==PurchaseLine.document_id).where(PurchaseLine.company_id==user.company_id,PurchaseLine.product_id==item.id,PurchaseDocument.kind=='po',PurchaseDocument.status.notin_(['cancelled','rejected','received','supplier_rejected'])).limit(1))
            if sales_open or purchase_open:fail(409,'catalogue_commitments','Resolve open Sales Order and Purchase Order commitments before blocking or deactivating this canonical item. You may unpublish it to prevent new storefront orders.')
        if resource.key == 'products' and item.uom_id != data.get('uom_id'):
            if db.scalar(select(PurchaseLine.id).where(PurchaseLine.company_id == user.company_id,PurchaseLine.product_id == item.id)):
                fail(409,'procurement_uom_in_use','Procurement history fixes this product base UOM. Create a new SKU for a different base UOM.')
            if db.scalar(select(Balance.id).where(Balance.company_id == user.company_id,Balance.product_id == item.id)):
                fail(409,'inventory_uom_in_use','Stock history fixes this product base UOM. Create a new SKU for a different base UOM.')
        if resource.key == 'uoms' and item.decimal_places != data.get('decimal_places'):
            if db.scalar(select(PurchaseLine.id).where(PurchaseLine.company_id == user.company_id,(PurchaseLine.uom_id == item.id) | (PurchaseLine.base_uom_id == item.id))):
                fail(409,'procurement_uom_in_use','Procurement history fixes this UOM precision. Create a different UOM instead.')
            if db.scalar(select(Balance.id).where(Balance.company_id == user.company_id,Balance.uom_id == item.id)):
                fail(409,'inventory_uom_in_use','Stock records fix this UOM precision. Create a different UOM instead.')
        if resource.key in ('bins','zones','racks','warehouses'):
            structural = {'bins':('warehouse_id','zone_id','rack_id','area_type'), 'zones':('warehouse_id','area_type'), 'racks':('zone_id',), 'warehouses':()}[resource.key]
            changed = any(getattr(item,key) != data.get(key) for key in structural)
            stmt = select(Balance.id).where(Balance.company_id == user.company_id)
            if resource.key == 'bins': stmt = stmt.where(Balance.bin_id == item.id)
            elif resource.key == 'warehouses': stmt = stmt.where(Balance.warehouse_id == item.id)
            else:
                stmt = stmt.join(m.Bin,m.Bin.id == Balance.bin_id).where((m.Bin.zone_id if resource.key == 'zones' else m.Bin.rack_id) == item.id)
            if changed and db.scalar(stmt): fail(409,'inventory_location_in_use','Stock history fixes this bin hierarchy and area. Create a new location instead.')
            if not data['is_active'] and item.is_active and db.scalar(stmt.where((Balance.quantity > 0) | (Balance.reserved > 0))):
                fail(409,'inventory_location_has_stock','Move or resolve all stock before deactivating this location.')
    if item and resource.key in ('customers','products'):
        from app.approvals.service import guard_master_change
        kind='credit_limit' if resource.key=='customers' else 'price'
        guard_master_change(db,item,kind,data['credit_limit' if kind=='credit_limit' else 'standard_selling_price'])
    if resource.key == 'customers' and not 'sales.credit.manage' in permission_codes(user):
        old_limit = item.credit_limit if item else Decimal(0)
        if data['credit_limit'] != old_limit:
            fail(403, 'credit_limit_permission', 'Only authorized finance administrators can change customer credit limits.')
    if resource.key == 'products' and item and item.uom_id != data['uom_id']:
        from app.sales.models import OrderLine, QuotationLine
        if any(db.scalar(select(model.id).where(model.company_id == user.company_id, model.product_id == item.id)) for model in (OrderLine, QuotationLine)):
            fail(409, 'sales_uom_in_use', 'This product has commercial document history. Keep its base UOM to preserve demand quantities.')
    if resource.key == 'customers' and 'crm.write' in permission_codes(user) and 'crm.manage' not in permission_codes(user):
        if item and item.sales_executive_id != user.id:
            fail(403, 'customer_assignment', 'Only CRM managers can change another executive’s customer.')
        assigned = data.get('sales_executive_id') or (user.id if not item else None)
        if assigned != user.id:
            fail(403, 'customer_assignment', 'Only CRM managers can change customer assignment.')
        data['sales_executive_id'] = assigned
        if data.get('territory_id') and (not item or item.territory_id != data['territory_id']):
            from app.crm.models import TerritoryAllocation
            if not db.scalar(select(TerritoryAllocation.id).where(TerritoryAllocation.company_id == user.company_id,
                    TerritoryAllocation.executive_id == user.id, TerritoryAllocation.territory_id == data['territory_id'])):
                fail(403, 'territory_not_allocated', 'Your manager must allocate this territory first.')
    if resource.key == 'customers' and item and data.get('sales_executive_id') != item.sales_executive_id:
        from app.crm.models import Visit
        if db.scalar(select(Visit.id).where(Visit.company_id == user.company_id, Visit.customer_id == item.id, Visit.ended_at.is_(None))):
            fail(409, 'visit_in_progress', 'Finish the customer’s active visit before changing its executive.')
    validate_references(db, resource, data, user, item)
    if not item:
        if not data['code']:
            seq_type = {'customers': 'CUSTOMER', 'suppliers': 'SUPPLIER'}.get(resource.key, resource.key.upper().replace('-', '_'))
            for _ in range(100):
                data['code'] = allocate_number(db, user.company_id, seq_type, resource.prefix)
                if not db.scalar(select(resource.model.id).where(resource.model.company_id == user.company_id, resource.model.code == data['code'])):
                    break
            else:
                fail(409, 'sequence_collision', 'Adjust the numbering sequence to avoid existing codes.')
        item = resource.model(id=uuid.uuid4(), company_id=user.company_id, version=1)
        db.add(item)
    else:
        item.version += 1
    if resource.key == 'customers':
        children(db, item, 'delivery_addresses', data.pop('delivery_addresses'), m.CustomerAddress)
        children(db, item, 'contacts', data.pop('contacts'), m.CustomerContact)
    if resource.key == 'suppliers':
        if data.get('status') == 'approved' and (not before or before.get('status') != 'approved') and 'onboarding.approve' not in permission_codes(user):
            fail(403, 'supplier_approval_authority', 'A supplier approver must approve this account. Use the supplier onboarding review workflow.')
        categories = data.pop('supplied_category_ids')
        from app.onboarding.service import protect_master
        protect_master(db,item,{**data,'supplied_category_ids':categories})
        item.supplied_categories = [company_record(db, m.SupplierCategory, c, user.company_id) for c in set(categories)]
        account = data.pop('bank_account', None)
        clear = data.pop('clear_bank_account', False)
        allowed = 'masters.supplier_bank.manage' in permission_codes(user)
        if not allowed:
            if account or clear or any(data[k] and data[k] != getattr(item, k, '') for k in ('bank_name', 'account_holder', 'ifsc')):
                fail(403, 'permission_denied', 'You cannot change supplier bank details.')
            for key in ('bank_name', 'account_holder', 'ifsc'):
                data.pop(key)
        elif clear or account:
            item.bank_account_encrypted = cipher().encrypt(account.encode()).decode() if account and not clear else ''
            item.bank_account_last4 = account[-4:] if account and not clear else ''
    for key, value in data.items():
        if isinstance(value, dict) or isinstance(value, list):
            value = jsonable_encoder(value)
        setattr(item, key, value)
    db.flush()
    db.refresh(item)
    after = values(resource, item, user)
    if resource.key == 'warehouses' or replenish_changed:
        from app.wms.service import refresh_requirements
        warehouses = [item] if resource.key == 'warehouses' else list(db.scalars(select(m.Warehouse).where(m.Warehouse.company_id == user.company_id)))
        if resource.key=='products':
            # A new zero-threshold disabled item has no stock/demand to reconcile.
            if not before and not item.auto_replenish and not item.reorder_level and not item.safety_stock:
                warehouses=[]
            elif item.auto_replenish:
                from app.procurement.models import Requirement,ReplenishmentEvaluation
                from app.wms.models import Balance
                relevant=set(db.scalars(select(m.ReplenishmentPolicy.warehouse_id).where(m.ReplenishmentPolicy.company_id==user.company_id,m.ReplenishmentPolicy.product_id==item.id)))
                for model in (Requirement,ReplenishmentEvaluation,Balance):
                    relevant.update(db.scalars(select(model.warehouse_id).where(model.company_id==user.company_id,model.product_id==item.id)))
                warehouses=[warehouse for warehouse in warehouses if warehouse.replenishment_enabled or warehouse.id in relevant]
        for warehouse in warehouses:
            if resource.key=='replenishment-policies' and warehouse.id!=item.warehouse_id:continue
            refresh_requirements(db,user,warehouse.id,item.id if resource.key == 'products' else item.product_id if resource.key=='replenishment-policies' else None)
    if resource.key=='service-coverage-policies':
        from app.procurement.service_coverage import evaluate_company
        evaluate_company(db,user,policy_id=item.id)
    audit(db, user, request_id, f'{resource.key}.{"updated" if record_id else "created"}', resource.key, item.id, before, after)
    db.commit()
    return output(resource, item, user)




