import type {Schema} from './index';
export type ServiceAction={key:string;title:string;schema:Schema;scope:string;can_manage:boolean};
export type ServiceItem={id:string;product_id:string;code:string;name:string;quantity:string;base_quantity:string;base_uom:string;uom:string;delivered:string;net:string;tax:string;issue?:string;received_description?:string};
export type ServiceOrder={id:string;code:string;status:string;customer_id:string;customer:string;total:string;currency:string;reference:string;delivery:Record<string,unknown>;lines:ServiceItem[];invoices:{id:string;code:string;status:string;amount:string}[]};
export type ReturnReceipt={id:string;quantity:string;bin_id:string;operation_id:string;reference:string;inspection:{result:string;findings:string;reference:string}|null;dispositions:{kind:string;quantity:string;reference:string;supplier_id:string|null}[]};
export type ServiceCase={id:string;code:string;order_id:string;customer_id:string;category:string;priority:string;subject:string;description:string;complainant:string;email?:string;phone?:string;status:string;version:number;created_by?:string;assigned_to?:string|null;created_at:string;response_due:string;resolution_due:string;responded_at:string|null;closed_at:string|null;root_cause?:string;response_breached:boolean;resolution_breached:boolean;lines:ServiceItem[];resolution:Record<string,string>;tracking_url?:string;
 rma:{id:string;code:string;version:number;status:string;lines:{order_line_id:string;product_id:string;product_code?:string;product_name?:string;base_uom?:string;quantity:string;receipts:ReturnReceipt[]}[]}|null;
 history:{id:string;kind:string;message:string;public:boolean;created_at:string}[];attachments:{id:string;filename:string;content_type:string}[];notifications?:{id:string;recipient:string;status:string;attempts:number;last_error:string}[]};
export type ServiceDashboard={weekly:{week:string;opened:number;closed:number}[];by_priority:Record<string,number>;total:number;open:number;closed:number;response_breached:number;resolution_breached:number;sla_compliance_percent:number|null;average_resolution_hours:number|null;returns_pending_approval:number;return_received_quantity:string;by_category:Record<string,number>;by_status:Record<string,number>;dispositions:Record<string,string>;notification_status:Record<string,number>;root_causes:{case:string;root_cause:string}[]};
export const serviceCategories=['wrong_item','short_delivery','damage','quality','billing','late_delivery'];
export function serviceActions(row:ServiceCase):string[]{
 if(row.status==='closed')return [];
 const keys=['update','comment'];
 if(!row.rma&&!['short_delivery','late_delivery','billing'].includes(row.category))keys.push('authorize-return');
 if(row.rma?.status==='pending_approval')keys.push('review-return');
 if(row.rma?.status==='approved')keys.push('receive','inspect','disposition');
 if(!row.resolution.kind)keys.push('resolve');
 if(row.resolution.kind==='refund'&&!row.resolution.refund_id)keys.push('link-refund');
 if(row.resolution.kind)keys.push('close');return keys;
}
