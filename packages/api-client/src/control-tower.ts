export type TowerMetric={section:string;key:string;label:string;value:string|number|null;unit:'money'|'count'|'percent'|'days';basis:string};
export type TowerGroup={dimension:string;id:string;label:string;value:string;documents:number};
export type TowerReport={starts_on:string;ends_on:string;current_as_of:string;generated_at:string;timezone:string;currency:string;finance_active:boolean;sections:Record<string,string>;metrics:TowerMetric[];groups:TowerGroup[]};
export type TowerEvidenceRow={id:string;label:string;value:string|number|null;status:string;path:string;[key:string]:unknown};
export type TowerEvidence={items:TowerEvidenceRow[];total:number;page:number;page_size:number;contribution_total:string;customers:{id:string;label:string;value:string}[];basis:string};
export function towerValue(metric:TowerMetric,currency:string):string{
 if(metric.value===null)return 'Unavailable';
 const value=Number(metric.value);
 if(metric.unit==='money')return new Intl.NumberFormat('en-IN',{style:'currency',currency,maximumFractionDigits:2}).format(value);
 return new Intl.NumberFormat('en-IN',{maximumFractionDigits:2}).format(value)+(metric.unit==='percent'?'%':metric.unit==='days'?' days':'');
}
