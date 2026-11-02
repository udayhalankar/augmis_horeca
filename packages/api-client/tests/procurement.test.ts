import assert from 'node:assert/strict';
import test from 'node:test';
import {procurementActions,procurementPrefill,type ProcurementAction,type ProcurementDocument} from '../src/index';
const catalog:ProcurementAction[]=['submit','review','distribute','acknowledge','track','match','submit-invoice','cancel'].map(key=>({key,title:key,group:'procurement',schema:{},scope:'action',can_manage:true}));
const doc=(values:Partial<ProcurementDocument>={}):ProcurementDocument=>({id:'po',code:'PO-1',kind:'po',status:'pending_approval',version:4,parent_id:'award',supplier_id:'vendor',supplier_name:'Supplier',warehouse_id:'warehouse',warehouse_name:'Warehouse',currency:'INR',total_amount:'118',due_on:'2026-11-01',reference:'',data:{freight:'0',other_charges:'0',charges_tax_rate:'0'},created_by:'maker',created_at:'',updated_at:'',lines:[{id:'po-line',source_line_id:'quote-line',product_id:'product',product_code:'P1',product_name:'Product',uom_id:'carton',base_uom_id:'each',uom_code:'CTN',base_uom_code:'EA',quantity:'2',base_quantity:'12',factor:'6',unit_price:'50',discount_percent:'0',tax_rate:'18',net_amount:'100',tax_amount:'18'}],...values});
test('procurement approval controls distinguish finance and purchasing authority',()=>{
 assert(!procurementActions(catalog,doc(),['srm.approve'],'maker').some(a=>a.key==='review'));
 assert(procurementActions(catalog,doc(),['srm.approve'],'reviewer').some(a=>a.key==='review'));
 assert(!procurementActions(catalog,doc({kind:'invoice'}),['srm.approve'],'reviewer').some(a=>a.key==='review'));
 assert(procurementActions(catalog,doc({kind:'payment'}),['srm.payment.approve'],'reviewer').some(a=>a.key==='review'));
});
test('supplier workflow cannot expose internal approval or matching actions',()=>{
 assert.deepEqual(procurementActions(catalog,doc({status:'approved'}),[],'vendor',true).map(a=>a.key),['acknowledge']);
 assert.deepEqual(procurementActions(catalog,doc({kind:'invoice',status:'matched'}),[],'vendor',true),[]);
});
test('invoice and dispatch defaults preserve canonical PO lines and purchase-unit quantities',()=>{
 const invoice=procurementPrefill('invoices',doc({status:'received'}));
 assert.equal(invoice.purchase_order_id,'po');assert.equal(invoice.declared_total,'118');
 assert.deepEqual((invoice.lines as {po_line_id:string;quantity:string}[]).map(l=>({id:l.po_line_id,qty:l.quantity})),[{id:'po-line',qty:'2'}]);
 const asn=procurementPrefill('asns',doc());assert.deepEqual(asn.lines,[{po_line_id:'po-line',quantity:'2'}]);
});
test('invoice correction preserves its original supplier invoice identity and current version',()=>{
 const corrected=procurementPrefill('invoices',doc({kind:'invoice',parent_id:'po-original',reference:'INV-1',data:{invoice_date:'2026-10-30',declared_total:'118'}}));
 assert.equal(corrected.version,4);assert.equal(corrected.purchase_order_id,'po-original');assert.equal(corrected.supplier_invoice_number,'INV-1');
});
