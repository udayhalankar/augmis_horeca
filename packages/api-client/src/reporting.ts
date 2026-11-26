export type ReportFilter='territory'|'role'|'customer'|'supplier'|'product';
export type ReportColumn={key:string;label:string;kind:'text'|'date'|'datetime'|'number'|'money'|'quantity';total:boolean};
export type ReportDefinition={key:string;title:string;module:string;filters:ReportFilter[];groups:string[];basis:string;columns:ReportColumn[]};
export type ReportCatalog={reports:ReportDefinition[];max_rows:null;max_excel_rows:number;formats:string[];pdf:'planned';scheduled_reports:'planned'};
export type ReportTotal={key:string;label:string;value:string;unit:string;partition:string};
export type ReportRow={id:string;path:string;[key:string]:string|number|boolean|null};
export type ReportResult={company_name:string;key:string;title:string;module:string;basis:string;all_history:boolean;date_filters:{starts_on:string|null;ends_on:string|null};starts_on:string;ends_on:string;timezone:string;currency:string;generated_at:string;filters:Partial<Record<ReportFilter,string>>;columns:ReportColumn[];items:ReportRow[];total:number;page:number;page_size:number;totals:ReportTotal[];group_by:string;groups:{id:string;label:string;rows:number;totals:ReportTotal[]}[]};
export type ReportingFilters={starts_on?:string;ends_on?:string;territory_id?:string;role_id?:string;customer_id?:string;supplier_id?:string;product_id?:string};
export function reportingQuery(filters:ReportingFilters):URLSearchParams{return new URLSearchParams(Object.entries(filters).filter(([,value])=>!!value) as [string,string][]);}
export function reportCell(value:unknown,column:ReportColumn,timezone='Asia/Kolkata'):string{
 if(value===null||value===undefined||value==='')return '—';
 if(typeof value==='boolean')return value?'Yes':'No';
 if(column.kind==='datetime')return new Date(String(value)).toLocaleString('en-IN',{timeZone:timezone});
 if(['money','number','quantity'].includes(column.kind))return new Intl.NumberFormat('en-IN',{maximumFractionDigits:column.kind==='money'?2:6}).format(Number(value));
 return ['status','classification','category','side'].includes(column.key)?String(value).replaceAll('_',' '):String(value);
}
export function reportTotal(total:ReportTotal):string{return total.label+': '+(total.partition?total.partition+' ':'')+new Intl.NumberFormat('en-IN',{maximumFractionDigits:total.unit==='money'?2:6}).format(Number(total.value));}
