import type {Schema} from './index';
export type LogisticsAction = {key:string;title:string;scope:'new'|'run'|'delivery'|'finance';schema:Schema;can_manage:boolean};
export type DeliveryLine = {order_line_id:string;product_id:string;product_code:string;product_name:string;uom_code:string;quantity:string;delivered:string;returned:string;remaining:string};
export type Delivery = {id:string;code:string;order_id:string;order_code:string;run_id:string|null;planned_date:string;promised_date:string;sequence:number;status:string;version:number;latitude:number;longitude:number;radius_m:number;cod_due:string;cod_collected:string;collection_outstanding:string;collection_review_required:boolean;customer:{id:string;name:string;phone:string;email:string};address:Record<string,unknown>;warehouse_id:string;weight_kg:string;currency:string;lines:DeliveryLine[];invoice_ready:boolean;attempts:{id:string;outcome:string;receiver:string;reason:string;position:Record<string,unknown>;created_at:string;evidence_ids:string[]}[];evidence:{id:string;kind:string;filename:string}[];history:{kind:string;data:Record<string,unknown>;created_at:string}[]};
export type DeliveryRun = {id:string;code:string;name:string;run_date:string;status:string;version:number;warehouse_id:string;driver_id:string;vehicle_id:string;transporter_id:string|null;driver_name:string;vehicle_name:string;transporter_name:string;stops:Delivery[];note:string};
export type LogisticsFinance = {id:string;version:number;status:string;amount:string;tax?:string;invoice_number?:string;reference:string;run_id?:string;delivery_id?:string;method?:string;review_reference?:string};
export type LogisticsKpis = {deliveries:number;due_deliveries:number;delivered_orders:number;otif_percent:string|null;fill_rate_percent:string|null;approved_freight:string;cost_per_delivery:string|null;uncollected_cod:string;basis:string};

/** UI eligibility is advisory; FastAPI rechecks permission, state and version. */
export function logisticsActionAllowed(key:string,status:string):boolean {
  const states:Record<string,string[]>={'collection-terms':['draft'],'cancel-run':['planned'],coordinates:['draft','planned','in_transit','partial','failed'],'run-edit':['planned'],sequence:['planned'],start:['planned'],complete:['started'],'check-in':['in_transit'],pod:['in_transit','arrived'],reschedule:['draft','planned','partial','failed','cancelled'],return:['partial','failed'],cancel:['draft','planned'],review:['pending','unreconciled']};
  return states[key]?.includes(status)??false;
}
export function navigationUrl(latitude:number,longitude:number) {return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(`${latitude},${longitude}`)}`;}
