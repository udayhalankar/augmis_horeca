import type {ResourceDefinition} from './index';
export type ProcurementAction = ResourceDefinition & {scope:'new'|'action'};
export type ProcurementLine = {id:string;source_line_id:string|null;requirement_id?:string|null;product_id:string|null;product_code:string;product_name:string;item_type?:string;uom_id:string;base_uom_id:string;uom_code:string;base_uom_code:string;quantity:string;base_quantity:string;factor:string;unit_price?:string;discount_percent?:string;tax_rate:string;net_amount?:string;tax_amount?:string};
export type ProcurementDocument = {id:string;code:string;kind:string;status:string;version:number;parent_id:string|null;supplier_id:string|null;supplier_name:string|null;warehouse_id:string|null;warehouse_name:string|null;currency:string;total_amount:string;due_on:string|null;reference:string;data:Record<string,unknown>;created_by?:string;reviewed_by?:string|null;note?:string;created_at:string;updated_at:string;lines:ProcurementLine[];history?:{id:string;action:string;note:string;actor_name:string;created_at:string;data:Record<string,unknown>}[];base_unit_landed_cost?:string|null;delivery_meets_requirement?:boolean;offer_current?:boolean};
export type PurchaseRequirement = {id:string;code:string;version:number;product_id:string|null;product_code:string;product_name:string;item_type?:string;catalogue_line?:boolean;specification?:Record<string,unknown>;warehouse_id:string;warehouse_name:string;uom_code:string;quantity:string;gross_requirement:string;committed_quantity:string;remaining_to_source:string;reason:string;status:string;needed_on:string|null;note:string};
export type ProcurementReceipt = {id:string;grn_id:string;grn_code:string;purchase_order_id:string;purchase_order_code:string;po_line_id:string;supplier_id:string;supplier_name:string;bin_id:string;product_id:string|null;product_code:string;uom_code:string;expected:string;received:string;damaged:string;accepted:string;rejected:string;hold:string;putaway:string;version:number};
export type SupplierPerformance = {supplier_id:string;supplier_code:string;supplier_name:string;purchase_orders:number;fully_received_orders:number;on_time_delivery_percent:string|null;overdue_open_orders:number;quality_receipt_line_pass_percent:string|null;receipt_lines_with_rejection:number;inspected_receipt_lines:number;quality_pending_receipt_lines:number;price_variance_amount:string;approved_invoice_amount:string;paid_amount:string;currency:string};
export type SupplierAccount = {finance_active?:boolean;supplier_id:string;supplier_code:string;supplier_name:string;status:string;is_active:boolean};
export type SupplierAccess = {id:string;user_id:string;email:string;supplier_id:string;supplier_name:string;is_active:boolean;version:number};
export const procurementTabs:Record<string,string>={replenishment:'Replenishment',requirements:'Requirements',requisitions:'Requisitions',rfqs:'RFQs',quotations:'Supplier quotations',awards:'Awards','purchase-orders':'Purchase Orders',asns:'Inbound / ASN',receipts:'GRN & QC',invoices:'Supplier invoices',payments:'Payments',performance:'Supplier performance',access:'Supplier logins'};
export const procurementKind:Record<string,string>={requisition:'requisitions',rfq:'rfqs',quotation:'quotations',award:'awards',po:'purchase-orders',asn:'asns',invoice:'invoices',payment:'payments'};
export function procurementActions(actions:ProcurementAction[],record:ProcurementDocument,permissions:string[],actor:string,portal=false):ProcurementAction[]{
 const keys:string[]=[];const kind=record.kind;const status=record.status;
 if(portal){if(kind==='po'&&status==='approved')keys.push('acknowledge');if(kind==='asn'&&['in_transit','part_received'].includes(status))keys.push('track');}
 else{
  if(['requisition','po'].includes(kind)&&status==='draft')keys.push('submit');
  if(status==='pending_approval'&&record.created_by!==actor&&permissions.includes(kind==='payment'?'srm.payment.approve':kind==='invoice'?'srm.invoice.approve':'srm.approve'))keys.push('review');
  if(kind==='rfq'&&status==='draft')keys.push('distribute');
  if(kind==='po'&&['approved','acknowledged','in_transit','part_received'].includes(status)&&record.lines.some(line=>line.item_type==='service'||line.item_type==='non_stock_goods'))keys.push('accept-nonstock');
  if(kind==='po'&&status==='approved')keys.push('acknowledge');
  if(kind==='asn'&&['in_transit','part_received'].includes(status))keys.push('track');
  if(kind==='invoice'&&['received','held','matched'].includes(status))keys.push('match');
  if(kind==='invoice'&&status==='matched')keys.push('submit-invoice');
  if(['requisition','rfq','award','po','invoice','asn'].includes(kind)&&!['cancelled','paid','part_paid','received'].includes(status))keys.push('cancel');
  if(kind==='invoice'&&['received','held','matched','pending_approval','rejected'].includes(status))keys.push('cancel');
 }
 return actions.filter(a=>a.scope==='action'&&a.can_manage&&keys.includes(a.key));
}
export function procurementPrefill(action:string,record:ProcurementDocument):Record<string,unknown>{
 if(action==='requisitions')return{};
 if(action==='rfqs')return{requisition_id:record.id};
 if(action==='quotations'){
  const rfq=record.kind==='rfq';
  return{rfq_id:rfq?record.id:record.parent_id,...(!rfq?{version:record.version,...record.data,supplier_reference:record.reference}:{}),supplier_id:record.supplier_id,
   lines:record.lines.map(l=>({rfq_line_id:rfq?l.id:l.source_line_id,unit_price:rfq?'0':l.unit_price,discount_percent:rfq?'0':l.discount_percent,tax_rate:l.tax_rate}))};
 }
 if(action==='awards')return{quotation_id:record.id};
 if(action==='purchase-orders')return{award_id:record.id};
 if(action==='asns')return{purchase_order_id:record.id,estimated_arrival:record.due_on,lines:record.lines.map(l=>({po_line_id:l.id,quantity:l.quantity}))};
 if(action==='invoices'){
  const invoice=record.kind==='invoice';
  return{purchase_order_id:invoice?record.parent_id:record.id,...(invoice?{version:record.version,...record.data,supplier_invoice_number:record.reference}:{declared_total:record.total_amount,
   freight:record.data.freight,other_charges:record.data.other_charges,charges_tax_rate:record.data.charges_tax_rate}),
   lines:record.lines.map(l=>({po_line_id:invoice?l.source_line_id:l.id,quantity:l.quantity,unit_price:l.unit_price,discount_percent:l.discount_percent,tax_rate:l.tax_rate}))};
 }
 if(action==='payments')return{invoice_id:record.id,amount:record.data.payment_balance??record.total_amount};
 return{};
}
