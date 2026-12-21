"""Catalogue import: a CSV of products where rows sharing a family code become one configurable product.

Like Magento or WooCommerce, a configurable product is one listing (one name, brand, category and HSN) with options such as
Size, Pack or Colour; every option combination keeps its own SKU so it can have its own price and stock.
Rows without a family code are simple products. Everything imports as a draft and waits on the Product approvals page."""
import csv
import io
import uuid
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.masters import schemas as ms
from . import catalog as cat

router = APIRouter(prefix='/api/v1', tags=['Storefront catalogue'])
manage = require_permission('masters.products.manage')
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
COLUMNS = ['family_code', 'product_name', 'sku', 'description', 'brand', 'category_code', 'subcategory_code', 'uom_code', 'hsn_sac', 'gst_rate',
           'preferred_supplier_code', 'option1_name', 'option1_value', 'option2_name', 'option2_value', 'option3_name', 'option3_value', 'price', 'cost']
REQUIRED = {'product_name', 'category_code', 'uom_code'}
SAMPLE = [
    ['PP-ROUND', 'PP round container with lid', '', 'Microwave-safe, leak-resistant, reusable PP.', '', 'HM-PKG', 'HM-PKG-PP', 'PACK', '3923', '18', '',
     'Capacity', '250 ml', 'Pack', '50 pcs', '', '', '', ''],
    ['PP-ROUND', 'PP round container with lid', '', '', '', 'HM-PKG', 'HM-PKG-PP', 'PACK', '3923', '18', '', 'Capacity', '500 ml', 'Pack', '50 pcs', '', '', '', ''],
    ['', 'Kitchen tongs', 'KT-300', 'Stainless steel, 300 mm.', '', 'HM-KIT', 'HM-KIT-SMALL', 'EA', '', '', '', '', '', '', '', '', '', '', ''],
]


class RowError(Exception):
    pass


def _decimal(value, label, line):
    if not value:
        return Decimal(0)
    try:
        return Decimal(value.replace(',', ''))
    except InvalidOperation:
        raise RowError(f'Line {line}: {label} must be a number.')


def read(content: bytes) -> list[dict]:
    if not content or len(content) > MAX_BYTES:
        fail(413, 'import_size', 'Upload a nonempty CSV file up to 5 MB.')
    try:
        reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig')))
        headers = [h.strip() for h in (reader.fieldnames or [])]
        missing = REQUIRED - set(headers)
        if missing:
            fail(422, 'import_columns', 'The file needs the columns: ' + ', '.join(sorted(missing)) + '. Download the template for the full list.')
        rows = []
        for raw in reader:
            if len(rows) >= MAX_ROWS:
                fail(413, 'import_rows', f'Split the file into parts of at most {MAX_ROWS} rows.')
            row = {(k or '').strip(): (v or '').strip() for k, v in raw.items()}
            if any(row.values()):
                row['_line'] = reader.line_num
                rows.append(row)
    except (UnicodeError, csv.Error):
        fail(422, 'import_csv', 'Save the file as CSV (UTF-8) and try again.')
    if not rows:
        fail(422, 'import_empty', 'The file has no product rows.')
    return rows


def groups_of(rows: list[dict]) -> list[list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        key = 'F:' + r['family_code'].upper() if r.get('family_code') else f"S:{r['_line']}"
        out.setdefault(key, []).append(r)
    return list(out.values())


def lookups(db, company_id):
    def by_code(model):
        return {r.code.upper(): r for r in db.scalars(select(model).where(model.company_id == company_id, model.is_active))}
    return {'category': by_code(master.ProductCategory), 'uom': by_code(master.Uom), 'supplier': by_code(master.Supplier)}


def template_for(first: dict, refs: dict) -> ms.ProductInput:
    line = first['_line']

    def ref(kind, code, label, required=False):
        if not code:
            if required:
                raise RowError(f'Line {line}: {label} is required.')
            return None
        row = refs[kind].get(code.upper())
        if not row:
            raise RowError(f'Line {line}: no active {label.lower()} has the code {code}. Create it first.')
        return row.id
    uom = ref('uom', first.get('uom_code', ''), 'Unit', True)
    gst = _decimal(first.get('gst_rate', ''), 'GST rate', line)
    try:
        return ms.ProductInput(code='', name=first['product_name'][:200], description=first.get('description', '')[:5000], brand=first.get('brand', '')[:100],
                               category_id=ref('category', first.get('category_code', ''), 'Category', True),
                               subcategory_id=ref('category', first.get('subcategory_code', ''), 'Subcategory'),
                               uom_id=uom, purchase_uom_id=uom, sales_uom_id=uom, hsn_sac=first.get('hsn_sac', '')[:20], gst_rate=gst,
                               preferred_supplier_id=ref('supplier', first.get('preferred_supplier_code', ''), 'Preferred supplier'),
                               catalogue_status='draft', in_catalogue=True, publish_to_ecommerce=False, sales_eligible=True, procurement_eligible=True)
    except ValidationError as exc:
        raise RowError(f'Line {line}: ' + '; '.join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()))


def options_of(row: dict) -> dict[str, str]:
    out = {}
    for n in (1, 2, 3):
        name, value = row.get(f'option{n}_name', ''), row.get(f'option{n}_value', '')
        if name and value:
            out[name[:40]] = value[:60]
        elif name or value:
            raise RowError(f"Line {row['_line']}: give both option{n}_name and option{n}_value, or neither.")
    return out


def import_group(db, user, request_id, group: list[dict], refs: dict) -> dict:
    first = group[0]
    template = template_for(first, refs)
    variants = [(r, options_of(r)) for r in group]
    if len(group) == 1 and not variants[0][1]:
        code = first.get('sku', '').upper()
        if code and db.scalar(select(master.Product.id).where(master.Product.company_id == user.company_id, master.Product.code == code)):
            return {'status': 'skipped', 'reason': f'SKU {code} already exists.'}
        product = template.model_copy(update={'code': code, 'standard_selling_price': _decimal(first.get('price', ''), 'Price', first['_line']),
                                              'standard_cost': _decimal(first.get('cost', ''), 'Cost', first['_line'])})
        cat.save_simple(db, user, request_id, cat.SimpleSave(product=product))
        return {'status': 'created', 'kind': 'simple', 'variants': 1}
    names = list(variants[0][1])
    if not names:
        raise RowError(f"Line {first['_line']}: rows sharing a family code need at least option1_name and option1_value (for example Size / 500 ml).")
    for r, opts in variants:
        if list(opts) != names:
            raise RowError(f"Line {r['_line']}: every row of family {first['family_code']} must use the same option names in the same order ({', '.join(names)}).")
    family_code = first['family_code'].upper()
    if db.scalar(select(master.ProductFamily.id).where(master.ProductFamily.company_id == user.company_id, master.ProductFamily.code == family_code)):
        return {'status': 'skipped', 'reason': f'Family {family_code} already exists. Edit it in Store products.'}
    attributes = [cat.Attribute(name=n, values=list(dict.fromkeys(o[n] for _, o in variants))) for n in names]
    web = cat.FamilyWeb(attributes=attributes, category_id=template.category_id, subcategory_id=template.subcategory_id)
    data = cat.ConfigurableSave(family_code=family_code, name=template.name, description=template.description, template=template, web=web,
                                variants=[cat.Variant(code=r.get('sku', '').upper(), options=o, standard_selling_price=_decimal(r.get('price', ''), 'Price', r['_line']),
                                                      standard_cost=_decimal(r.get('cost', ''), 'Cost', r['_line'])) for r, o in variants])
    cat.save_configurable(db, user, request_id, data)
    return {'status': 'created', 'kind': 'configurable', 'variants': len(variants)}


def run_import(db, user, request_id, content: bytes) -> dict:
    rows = read(content)
    refs = lookups(db, user.company_id)
    created = {'simple': 0, 'configurable': 0, 'variants': 0}
    skipped, errors = [], []
    for group in groups_of(rows):
        label = group[0].get('family_code') or group[0].get('product_name') or f"line {group[0]['_line']}"
        try:
            out = import_group(db, user, request_id, group, refs)
        except RowError as exc:
            db.rollback()
            errors.append({'listing': label, 'message': str(exc)})
            continue
        except ValidationError as exc:
            db.rollback()
            errors.append({'listing': label, 'message': f"Line {group[0]['_line']}: " + '; '.join(e['msg'] for e in exc.errors())})
            continue
        except Exception as exc:   # one bad listing must not stop the rest; the API error text is safe to show
            db.rollback()
            detail = getattr(exc, 'detail', None)
            if detail is None:
                raise
            errors.append({'listing': label, 'message': detail if isinstance(detail, str) else detail.get('message', 'Could not save.')})
            continue
        if out['status'] == 'skipped':
            skipped.append({'listing': label, 'message': out['reason']})
        else:
            created[out['kind']] += 1
            created['variants'] += out['variants']
    return {'rows': len(rows), 'created': created, 'skipped': skipped, 'errors': errors}


@router.get('/commerce/admin/catalog/import/template.csv')
def import_template(user: User = Depends(manage)):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    w.writerows(SAMPLE)
    return Response(out.getvalue().encode('utf-8-sig'), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="catalogue-import-template.csv"', 'Cache-Control': 'no-store'})


@router.post('/commerce/admin/catalog/import')
async def import_catalogue(request: Request, file: UploadFile = File(), user: User = Depends(manage), db: Session = Depends(get_db)):
    content = await file.read(MAX_BYTES + 1)
    return run_import(db, user, request.state.request_id, content)
