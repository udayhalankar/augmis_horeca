"""Report definitions are shared by query, screen, grouping and export."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Column:
    key: str
    label: str
    kind: str = 'text'
    total: bool = False

def columns(*items):
    return tuple(Column(*item) for item in items)

COMMON=columns(('date','Date','date'),('reference','Reference'),('status','Status'))
PARTIES=columns(('territory','Territory'),('executive','Responsible colleague'),('customer','Customer'))
PRODUCT=columns(('product','Product'),('uom','UOM'))
MONEY=columns(('currency','Currency'),('net','Net','money',True),('tax','Tax','money',True),('total','Total','money',True))
@dataclass(frozen=True)
class Definition:
    key: str
    title: str
    module: str
    filters: tuple[str,...]
    columns: tuple[Column,...]
    basis: str
    groups: tuple[str,...] = ()

SALES=('territory','role','customer','product')
CRM=('territory','role','customer')
PROC=('role','supplier','product')
REPORTS=[
 Definition('sales-orders','Sales order lines','sales',SALES,COMMON+PARTIES+PRODUCT+columns(('quantity','Order quantity','quantity',True))+MONEY,
 'One line per Sales Order created in the period, including drafts and cancelled records with their current status. Values are immutable order pricing snapshots, excluding header delivery charges. Quantity is sales UOM.',('territory','customer','product','executive','status')),
 Definition('quotations','Quotation revisions','sales',SALES,COMMON+PARTIES+PRODUCT+columns(('revision','Revision','number'),('quantity','Quoted quantity','quantity',True))+MONEY,
 'One line per saved quotation revision created in period. Revisions are separate offers, not cumulative revenue; totals must not be interpreted as won sales.',('territory','customer','product','executive','status')),
 Definition('invoiced-sales','Invoiced net sales','sales',SALES,COMMON+PARTIES+PRODUCT+columns(('order_code','Sales Order'),('currency','Currency'),('net','Signed net sales','money',True)),
 'Posted customer invoice lines less posted credit-note lines, by posting date, excluding GST. Territory/category use current masters; executive is the originating order executive. Delivery and unattributed revenue remain visible. Same facts as Control Tower invoiced net sales.',('territory','customer','product','executive','status')),
 Definition('prospects','Prospect directory','crm',CRM,COMMON+PARTIES+columns(('classification','Classification'),('currency','Currency'),('potential','Monthly potential','money',True)),
 'Prospects created in period, with current classification, territory, executive and status. Potential is declared monthly potential, not earned revenue.',('territory','customer','executive','status')),
 Definition('visits','Field visits','crm',CRM,COMMON+PARTIES+columns(('prospect','Prospect'),('ended_at','Ended at','datetime'),('minutes','Visit minutes','number',True),('distance','Check-in distance (m)','number'),('next_action','Next action')),
 'One visit started in period. Duration is completed elapsed time; open visits have no duration. Scope follows CRM executive access.',('territory','customer','executive','status')),
 Definition('pipeline','CRM opportunity pipeline','crm',CRM,COMMON+PARTIES+columns(('prospect','Prospect'),('currency','Currency'),('expected','Expected value','money',True),('probability','Probability %','number'),('weighted','Weighted pipeline','money',True),('expected_close','Expected close','date')),
 'Opportunities created in period with current stage and expected value. Weighted value = expected value × recorded probability / 100, not booked revenue.',('territory','customer','executive','status')),
 Definition('stock-balances','Closing stock balances','inventory',('product',),columns(('date','As of','date'),('warehouse','Warehouse'),('bin','Bin'),('status','Bucket'))+PRODUCT+columns(('quantity','On hand','quantity',True),('reserved','Reserved','quantity',True),('available','Eligible available','quantity',True)),
 'Historical closing physical quantities reconstructed from all Inventory Ledger movements through period end; period start does not limit balance history. Availability applies current WMS storage hierarchy eligibility. Base UOM quantities; no price estimate.',('warehouse','product','status')),
 Definition('stock-ledger','Inventory movement ledger','inventory',('role','product'),COMMON+columns(('executive','Recorded by'),('warehouse','Warehouse'),('bin','Bin'))+PRODUCT+columns(('quantity_in','Quantity in','quantity',True),('quantity_out','Quantity out','quantity',True),('reserved_change','Reserved change','quantity',True)),
 'Every physical movement recorded in period, including both legs of internal transfers. Summed movement volume is not sales consumption. Quantities are base UOM.',('warehouse','product','executive','status')),
 Definition('purchase-orders','Purchase order lines','procurement',PROC,COMMON+columns(('supplier','Supplier'),('executive','Buyer'),('due_on','Due date','date'))+PRODUCT+columns(('quantity','Ordered base qty','quantity',True),('accepted','Accepted base qty','quantity',True),('remaining','Unaccepted base qty','quantity',True))+MONEY,
 'PO lines on orders created in period, with current lifecycle and accepted GRN quantities. Net/tax are contracted line values; header freight/charges excluded. Quantity columns use base UOM.',('supplier','product','executive','status')),
 Definition('goods-receipts','Goods receipt and QC','procurement',PROC,COMMON+columns(('supplier','Supplier'),('executive','Received by'),('purchase_order','Purchase Order'))+PRODUCT+columns(('received','Received base qty','quantity',True),('accepted','Accepted base qty','quantity',True),('rejected','Damaged/rejected base qty','quantity',True),('hold','Hold base qty','quantity',True)),
 'PO-linked GRN lines physically recorded in period, with current QC dispositions. Unlinked external receipts remain in the Inventory Ledger report.',('supplier','product','executive','status')),
 Definition('deliveries','Delivery performance','logistics',SALES,COMMON+PARTIES+columns(('run','Delivery run'),('driver','Driver'))+PRODUCT+columns(('promised','Original promise','date'),('quantity','Planned base qty','quantity',True),('delivered','Delivered base qty','quantity',True),('returned','Returned base qty','quantity',True),('fill_percent','Line fill %','number'),('on_time_in_full','On time in full')),
 'One planned delivery line with original promise in period. Cumulative POD and return quantities reflect current state. Fill is per line, never a sum of different UOM quantities. OTIF requires fully delivered by original promise.',('territory','customer','product','executive','status')),
 Definition('freight','Freight billing','logistics',('role',),COMMON+columns(('executive','Recorded by'),('run','Delivery run'),('transporter','Transporter'))+MONEY,
 'Freight invoices on runs dated in period, including current approval status. Approved freight is distinct from unapproved claims; this report does not imply own-fleet full costing.',('executive','status')),
 Definition('finance-journal','Posted accounting journal','finance',('territory','role','customer','supplier','product'),COMMON+PARTIES+columns(('supplier','Supplier'),('product','Product'),('account','Account'),('currency','Currency'),('debit','Debit','money',True),('credit','Credit','money',True)),
 'One posted journal entry leg dated in period. Product filters only match journals with an explicit canonical product_id; unallocated entries remain unassigned. Filtering a party/product can show only one side of a balanced journal.',('territory','customer','supplier','product','executive','account')),
 Definition('ar-aging','Receivables aging','finance',('territory','role','customer'),COMMON+PARTIES+columns(('due_on','Due date','date'),('days_overdue','Days overdue','number'),('currency','Currency'),('outstanding','Outstanding','money',True)),
 'Canonical Finance AR aging as of period end, after allocations posted through that date. Includes opening AR and customer refunds. Period start does not limit opening balance history. Role is current customer-assigned executive.',('territory','customer','executive','status')),
 Definition('ap-aging','Payables aging','finance',('supplier',),COMMON+columns(('supplier','Supplier'),('due_on','Due date','date'),('days_overdue','Days overdue','number'),('currency','Currency'),('outstanding','Outstanding','money',True)),
 'Canonical Finance AP aging as of period end, after dated allocations, including opening AP. Period start does not limit balance history.',('supplier','status')),
 Definition('gst-register','GST sales and purchase register','finance',('territory','role','customer','supplier'),COMMON+PARTIES+columns(('supplier','Supplier'),('side','Register'),('gstin','GSTIN'),('currency','Currency'),('net','Signed taxable value','money',True),('tax','Signed tax','money',True),('cgst','CGST','money',True),('sgst','SGST','money',True),('igst','IGST','money',True),('unclassified','Unclassified tax','money',True)),
 'Canonical Finance GST register for posting dates in period, preserving signed credit/debit notes and current tax eligibility. Role is document creator.',('territory','customer','supplier','executive','side')),
 Definition('service-cases','Customer complaints and SLA','service',('territory','role','customer','product'),COMMON+PARTIES+columns(('order_code','Sales Order'),('category','Category'),('priority','Priority'),('response_due','Response due','datetime'),('resolution_due','Resolution due','datetime'),('responded_at','First response','datetime'),('closed_at','Closed at','datetime'),('response_breached','Response breached'),('resolution_breached','Resolution breached')),
 'One case created in period, with current state and SLA timestamps. Product filter matches complaint lines, without duplicating the case. Role is assigned service colleague, otherwise case creator. Private contact details and narrative are excluded.',('territory','customer','executive','status','category')),
 Definition('return-receipts','Physical customer return receipts','service',('territory','role','customer','product'),COMMON+PARTIES+columns(('case_code','Customer case'),('order_code','Sales Order'))+PRODUCT+columns(('quantity','Returned base qty','quantity',True)),
 'Actual service return-received events in period, linked back through warehouse operation to RMA/case/order/product. This is not requested or authorized return quantity.',('territory','customer','product','executive','status')),
]
BY_KEY={r.key:r for r in REPORTS}
SOURCE_PERMISSIONS={'sales':'sales.view','crm':'crm.view','inventory':'wms.view','procurement':'srm.view','logistics':'logistics.all.view','finance':'finance.view','service':'service.view'}
