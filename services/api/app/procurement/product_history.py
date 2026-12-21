"""Purchase facts shown next to a product: preferred supplier, where it was last ordered from and recent orders.

Only staff who can see company procurement documents (srm.internal) get this; supplier logins and customers never do."""
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from . import models as m
from .common import VOID

router = APIRouter(prefix='/api/v1', tags=['Supplier relationship & procurement'])
internal = require_permission('srm.internal')
NOT_ORDERED = ('draft', 'pending_approval', *VOID)


def supplier_out(row):
    return {'id': row.id, 'code': row.code, 'name': row.name} if row else None


def purchase_history(db: Session, company_id: uuid.UUID, product_ids: list[uuid.UUID], limit: int = 5) -> dict:
    products = {p.id: p for p in db.scalars(select(master.Product).where(master.Product.company_id == company_id, master.Product.id.in_(product_ids)))}
    if not products:
        fail(404, 'product_missing', 'Product not found.')
    preferred_ids = list(dict.fromkeys(p.preferred_supplier_id for p in products.values() if p.preferred_supplier_id))
    suppliers = {s.id: s for s in db.scalars(select(master.Supplier).where(master.Supplier.company_id == company_id, master.Supplier.id.in_(preferred_ids)))} if preferred_ids else {}
    D, L = m.Document, m.Line
    ordered = [D.company_id == company_id, L.company_id == company_id, D.kind == 'po', D.status.notin_(NOT_ORDERED), L.product_id.in_(list(products))]
    rows = db.execute(select(D, L).join(L, L.document_id == D.id).where(*ordered).order_by(D.created_at.desc(), D.code.desc()).limit(limit)).all()
    used = db.execute(select(D.supplier_id, func.count(func.distinct(D.id)), func.max(D.created_at)).join(L, L.document_id == D.id).where(*ordered)
                      .group_by(D.supplier_id).order_by(func.max(D.created_at).desc()).limit(10)).all()
    extra = {s.id: s for s in db.scalars(select(master.Supplier).where(master.Supplier.company_id == company_id,
                                                                         master.Supplier.id.in_({r[0].supplier_id for r in rows} | {u[0] for u in used})))}
    suppliers.update(extra)
    uoms = {u.id: u.code for u in db.scalars(select(master.Uom).where(master.Uom.id.in_({r[1].uom_id for r in rows})))} if rows else {}

    def order(doc, line):
        product = products[line.product_id]
        return {'po_id': doc.id, 'po_code': doc.code, 'ordered_at': doc.created_at, 'status': doc.status, 'supplier': supplier_out(suppliers.get(doc.supplier_id)),
                'product_id': product.id, 'product_code': product.code, 'product_name': product.name, 'variant': product.variant_description,
                'quantity': line.quantity, 'uom': uoms.get(line.uom_id, ''), 'unit_price': line.unit_price, 'currency': doc.currency}
    recent = [order(d, l) for d, l in rows]
    return {'preferred_suppliers': [supplier_out(suppliers[i]) for i in preferred_ids if i in suppliers],
            'last_order': recent[0] if recent else None, 'recent_orders': recent,
            'suppliers_used': [{'supplier': supplier_out(suppliers.get(s)), 'orders': n, 'last_ordered_at': last} for s, n, last in used if s]}


@router.get('/procurement/product-purchases')
def product_purchases(product_ids: str = Query(min_length=36, max_length=37 * 200), user: User = Depends(internal), db: Session = Depends(get_db)):
    """Purchase facts for one product, or for all variants of a configurable product (pass their ids comma-separated)."""
    try:
        ids = list(dict.fromkeys(uuid.UUID(i.strip()) for i in product_ids.split(',') if i.strip()))
    except ValueError:
        fail(422, 'product_ids', 'Pass product ids separated by commas.')
    return purchase_history(db, user.company_id, ids)
