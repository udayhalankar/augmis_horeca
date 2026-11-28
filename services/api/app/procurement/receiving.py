"""PO/ASN/accepted-GRN provenance. Physical quantities are still posted by WMS."""
import uuid
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import select, func
from app.core.security import fail
from app.masters import models as master
from app.wms import models as stock
from . import common as p, models as m


def receiving_plan(db,data,user):
    if not data.purchase_order_id:
        if data.asn_id or any(r.purchase_order_line_id for r in data.lines):fail(422,'po_reference_required','Select the internal Purchase Order for these receipt lines.')
        found = db.scalar(select(m.Document.id).where(m.Document.company_id == user.company_id,m.Document.kind == 'po',func.upper(m.Document.code) == data.supplier_po_reference.upper()))
        if found:fail(409,'internal_po_link_required','Use the internal PO selector; an external reference cannot bypass its receipt controls.')
        return None
    po = p.doc(db,data.purchase_order_id,user,'po');p.supplier(db,po.supplier_id,user)
    if po.status not in ('acknowledged','in_transit','part_received'):fail(409,'po_receiving_state','Receive an acknowledged Purchase Order with outstanding quantities.')
    if po.supplier_id != data.supplier_id or po.code.casefold() != data.supplier_po_reference.casefold():fail(422,'grn_supplier_po','The supplier and PO reference must match the selected internal PO.')
    bin = p.own(db,master.Bin,data.bin_id,user)
    if bin.warehouse_id != po.warehouse_id:fail(422,'po_receiving_warehouse','Receive goods in the Purchase Order warehouse.')
    asn = p.doc(db,data.asn_id,user,'asn') if data.asn_id else None
    if asn and (asn.parent_id != po.id or asn.status not in ('in_transit','part_received')):fail(409,'asn_receiving_state','Choose an outstanding ASN belonging to this Purchase Order.')
    sources = {r.id:r for r in p.rows(db,po)};asn_lines = {r.source_line_id:r for r in p.rows(db,asn)} if asn else {}
    prepared = []
    for value in data.lines:
        source = sources.get(value.purchase_order_line_id)
        if not source or source.product_id != value.product_id:fail(422,'grn_po_line','Choose the matching Purchase Order line for every product.')
        existing = list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.po_line_id == source.id)))
        remaining = source.base_quantity-sum((r.received for r in existing),D(0))
        if value.expected_quantity > remaining or value.received_quantity > remaining:fail(409,'po_over_receipt','This receipt exceeds the Purchase Order remaining base quantity.')
        asn_line = asn_lines.get(source.id)
        if asn:
            if not asn_line:fail(422,'asn_product','This product was not advised in the selected ASN.')
            asn_remaining = asn_line.base_quantity-sum((r.received for r in existing if r.asn_line_id == asn_line.id),D(0))
            if value.expected_quantity != asn_remaining:fail(409,'asn_expected_quantity','Expected quantity must equal this ASN line remaining base quantity; record actual shortage in Received.')
        else:
            # Unadvised receiving must not consume stock promised by other open ASNs.
            advised = D(0)
            for line in db.scalars(select(m.Line).join(m.Document,m.Document.id == m.Line.document_id).where(m.Line.company_id == user.company_id,
                m.Document.kind == 'asn',m.Document.status.in_(['in_transit','part_received']),m.Line.source_line_id == source.id)):
                advised += line.base_quantity-sum((r.received for r in existing if r.asn_line_id == line.id),D(0))
            if value.expected_quantity > remaining-advised:fail(409,'asn_link_required','Select the ASN covering these goods instead of receiving its quantity again without advice.')
        prepared.append((value,source,asn_line))
    return po,asn,prepared


def received(db,plan,op,user):
    if not plan:return
    po,asn,prepared = plan
    for value,source,asn_line in prepared:
        row = m.ReceiptLine(company_id=user.company_id,grn_id=op.id,po_line_id=source.id,asn_line_id=asn_line.id if asn_line else None,
            bin_id=op.data['bin_id'],product_id=source.product_id,expected=value.expected_quantity,received=value.received_quantity,
            damaged=value.damaged_quantity,accepted=0,rejected=0,hold=0,putaway=0)
        db.add(row)
    op.data = {**op.data,'po_provenance':'approved_internal_purchase_order','purchase_order_id':str(po.id),'purchase_order_code':po.code,'asn_id':str(asn.id) if asn else None}
    db.flush();update_receipt_status(db,po,user)
    if asn:update_receipt_status(db,asn,user)
    p.event(db,user,po,'po.goods_received',data={'grn_id':str(op.id),'asn_id':str(asn.id) if asn else None})


def update_receipt_status(db,item,user):
    lines = p.rows(db,item)
    def quantity(line):
        if item.kind=='po' and line.data.get('item_type') in ('service','non_stock_goods'):
            return sum((r.quantity for r in db.scalars(select(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id==line.id))),D(0))
        condition = m.ReceiptLine.po_line_id == line.id if item.kind == 'po' else m.ReceiptLine.asn_line_id == line.id
        return sum((r.received for r in db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,condition))),D(0))
    item.status = 'received' if all(quantity(line) == line.base_quantity for line in lines) else 'part_received';item.version += 1


def tracked_rows(db,data,user):
    return list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.product_id == data.product_id,
        m.ReceiptLine.bin_id == (data.bin_id if hasattr(data,'bin_id') else data.source_bin_id))))


def inspect(db,data,op,user):
    rows = tracked_rows(db,data,user);qty = data.accepted_quantity+data.rejected_quantity+data.hold_quantity
    if not data.receipt_line_id:
        tracked = sum(((r.hold if data.source_bucket == 'hold' else r.received-r.damaged-r.accepted-r.rejected-r.hold) for r in rows),D(0))
        balance = db.scalar(select(stock.Balance).where(stock.Balance.company_id == user.company_id,stock.Balance.product_id == data.product_id,
            stock.Balance.bin_id == data.bin_id,stock.Balance.bucket == data.source_bucket))
        if qty > (balance.quantity if balance else D(0))-tracked:fail(409,'receipt_qc_reference_required','Select the PO receipt line so acceptance/rejection is auditable and invoices match actual accepted goods.')
        return
    row = p.own(db,m.ReceiptLine,data.receipt_line_id,user)
    if row not in rows:fail(422,'receipt_qc_scope','Select the receipt line for this product and receiving bin.')
    free = row.hold if data.source_bucket == 'hold' else row.received-row.damaged-row.accepted-row.rejected-row.hold
    if qty > free:fail(409,'receipt_qc_quantity','Inspection exceeds this receipt line uninspected or held quantity.')
    row.accepted += data.accepted_quantity;row.rejected += data.rejected_quantity
    row.hold += data.hold_quantity-(qty if data.source_bucket == 'hold' else 0);row.version += 1
    po_line = p.own(db,m.Line,row.po_line_id,user);po = p.doc(db,po_line.document_id,user,'po')
    p.event(db,user,po,'receipt.qc_recorded',data.note,{'qc_operation_id':str(op.id),'accepted':str(data.accepted_quantity),
        'rejected':str(data.rejected_quantity),'hold':str(data.hold_quantity),'source_bucket':data.source_bucket},receipt=row)


def putaway(db,data,op,user):
    rows = tracked_rows(db,data,user)
    if not data.receipt_line_id:
        tracked = sum((r.accepted-r.putaway for r in rows),D(0))
        balance = db.scalar(select(stock.Balance).where(stock.Balance.company_id == user.company_id,stock.Balance.product_id == data.product_id,
            stock.Balance.bin_id == data.source_bin_id,stock.Balance.bucket == 'accepted'))
        if data.quantity > (balance.quantity if balance else D(0))-tracked:fail(409,'receipt_putaway_reference_required','Select the PO receipt line when putting away accepted procurement stock.')
        return
    row = p.own(db,m.ReceiptLine,data.receipt_line_id,user)
    if row not in rows:fail(422,'receipt_putaway_scope','Select the receipt line for this source product and bin.')
    if data.quantity > row.accepted-row.putaway:fail(409,'receipt_putaway_quantity','Putaway exceeds accepted goods remaining on this receipt line.')
    row.putaway += data.quantity;row.version += 1
    line = p.own(db,m.Line,row.po_line_id,user);po = p.doc(db,line.document_id,user,'po')
    p.event(db,user,po,'receipt.putaway',data.note,{'operation_id':str(op.id),'base_quantity':str(data.quantity)},receipt=row)


def quarantine(db,row,bucket,user):
    if bucket == 'hold':return row.hold
    removed = sum((D(event.data['quantity']) for event in db.scalars(select(m.Event).where(m.Event.company_id == user.company_id,
        m.Event.receipt_line_id == row.id,m.Event.action == 'receipt.quarantine_removed')) if event.data['bucket'] == bucket),D(0))
    return (row.damaged if bucket == 'damage' else row.rejected)-removed


def resolve_quarantine(db,data,qty,user):
    rows = tracked_rows(db,data,user)
    if data.source_bucket == 'available':
        if data.receipt_line_id:fail(422,'available_stock_provenance','Use an ordinary stock disposition after putaway; supplier receipt quality remains historical.')
        return None
    if not data.receipt_line_id:
        tracked = sum((quarantine(db,row,data.source_bucket,user) for row in rows),D(0))
        balance = db.scalar(select(stock.Balance).where(stock.Balance.company_id == user.company_id,stock.Balance.product_id == data.product_id,
            stock.Balance.bin_id == data.bin_id,stock.Balance.bucket == data.source_bucket))
        if qty > (balance.quantity if balance else D(0))-tracked:fail(409,'receipt_disposition_reference','Select the receipt line to resolve or remove its quarantined stock.')
        return None
    row = p.own(db,m.ReceiptLine,data.receipt_line_id,user)
    if row not in rows or qty > quarantine(db,row,data.source_bucket,user):fail(409,'receipt_disposition_quantity','This quantity is not physically present on the selected receipt line.')
    return row


def disposition(db,data,op,user):
    row = resolve_quarantine(db,data,data.quantity,user)
    if not row:return
    source = {'hold':'hold','damage':'damaged','rejected':'rejected'}[data.source_bucket]
    target = 'hold' if data.target_bucket == 'hold' else 'damaged'
    setattr(row,source,getattr(row,source)-data.quantity);setattr(row,target,getattr(row,target)+data.quantity);row.version += 1
    po_line = p.own(db,m.Line,row.po_line_id,user);po = p.doc(db,po_line.document_id,user,'po')
    p.event(db,user,po,'receipt.disposition',data.note,{'operation_id':str(op.id),'from':data.source_bucket,'to':data.target_bucket,'quantity':str(data.quantity)},receipt=row)


def adjustment(db,op,user,delta):
    if op.data['bucket'] == 'available':
        if op.data.get('receipt_line_id'):fail(422,'available_stock_provenance','Ordinary storage adjustments do not rewrite historical supplier acceptance. Leave the receipt reference empty.')
        return
    ident = op.data.get('receipt_line_id')
    if delta >= 0:
        if ident:fail(422,'receipt_adjustment_gain','A positive adjustment cannot invent received PO quantities. Record an actual approved PO receipt instead.')
        return
    data = SimpleNamespace(product_id=uuid.UUID(op.data['product_id']),bin_id=uuid.UUID(op.data['bin_id']),source_bucket=op.data['bucket'],receipt_line_id=uuid.UUID(ident) if ident else None)
    row = resolve_quarantine(db,data,-delta,user)
    if not row:return
    bucket = data.source_bucket
    if bucket == 'hold':row.hold += delta;row.rejected -= delta;bucket = 'rejected'
    row.version += 1;line = p.own(db,m.Line,row.po_line_id,user);po = p.doc(db,line.document_id,user,'po')
    p.event(db,user,po,'receipt.quarantine_removed',op.note,{'operation_id':str(op.id),'bucket':bucket,'quantity':str(-delta)},receipt=row)


def receipts(db,user,po_id=None):
    stmt = select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id)
    if po_id:stmt = stmt.join(m.Line,m.Line.id == m.ReceiptLine.po_line_id).where(m.Line.document_id == po_id)
    result = []
    for row in db.scalars(stmt.order_by(m.ReceiptLine.created_at,m.ReceiptLine.id)):
        line = p.own(db,m.Line,row.po_line_id,user);po = p.doc(db,line.document_id,user,'po');grn = p.own(db,stock.Operation,row.grn_id,user)
        result.append({'id':row.id,'grn_id':row.grn_id,'grn_code':grn.code,'purchase_order_id':po.id,'purchase_order_code':po.code,
            'po_line_id':row.po_line_id,'supplier_id':po.supplier_id,'supplier_name':p.supplier(db,po.supplier_id,user,False).name,
            'bin_id':row.bin_id,'product_id':row.product_id,'product_code':line.data['product_code'],'uom_code':line.data['base_uom_code'],
            'expected':row.expected,'received':row.received,'damaged':row.damaged,'accepted':row.accepted,'rejected':row.rejected,'hold':row.hold,'putaway':row.putaway,'version':row.version})
    return result
