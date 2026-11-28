'use client';
import {CardCarousel} from '@/components/ui/card-carousel';
import {useCallback,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {towerValue,type TowerReport,type TowerMetric,type TowerEvidence,type TowerEvidenceRow} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import {RecordTable} from '@/components/ui/data-table';
import {RecordDialog} from '@/components/ui/record-dialog';
import {FormField} from '@/components/ui/form-field';
import {Button,FormActions} from '@/components/ui/form';
const human=(value:string)=>value.replaceAll('_',' ');
const fields=['territory','customer','executive','product','category'];
type Drill={metric:TowerMetric;filter:Record<string,string>;page:number};
function Facts({value}:{value:unknown}){
 if(value===null||value===undefined)return <span>—</span>;
 if(Array.isArray(value))return <ul>{value.map((item,i)=><li key={i}><Facts value={item}/></li>)}</ul>;
 if(typeof value==='object')return <dl>{Object.entries(value).filter(([k])=>k!=='id'&&k!=='path'&&k!=='source_key'&&!k.endsWith('_id')&&!k.endsWith('_ids')).map(([k,v])=><div key={k}><dt><strong>{human(k)}</strong></dt><dd><Facts value={v}/></dd></div>)}</dl>;
 return <span>{String(value)}</span>;
}
export function ControlTower(){
 const {user}=useSession();const epoch=useRef(0);const evidenceEpoch=useRef(0);
 const [report,setReport]=useState<TowerReport|null>(null);const [section,setSection]=useState('commercial');
 const [start,setStart]=useState('');const [end,setEnd]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);
 const [drill,setDrill]=useState<Drill|null>(null);const [evidence,setEvidence]=useState<TowerEvidence|null>(null);const [detail,setDetail]=useState<TowerEvidenceRow|null>(null);const [evidenceError,setEvidenceError]=useState('');
 const [dimension,setDimension]=useState('territory');
 const allowed=!!user?.permissions.includes('owner.view');
 const load=useCallback(async(starts_on='',ends_on='')=>{
  const ticket=++epoch.current;setBusy(true);setError('');setDrill(null);setDetail(null);
  try{const data=await api.request<TowerReport>('/control-tower/report?'+new URLSearchParams({...starts_on?{starts_on}:{},...ends_on?{ends_on}:{}}));if(ticket!==epoch.current)return;setReport(data);setStart(data.starts_on);setEnd(data.ends_on);}
  catch(e){if(ticket===epoch.current){setReport(null);setError((e as Error).message);}}finally{if(ticket===epoch.current)setBusy(false);}
 },[]);
 useEffect(()=>{const timer=setTimeout(()=>{if(allowed)void load();},0);return()=>{clearTimeout(timer);epoch.current+=1;};},[allowed,load]);
 useEffect(()=>{
  const ticket=++evidenceEpoch.current;
  if(drill&&report){
   const query=new URLSearchParams({starts_on:report.starts_on,ends_on:report.ends_on,page:String(drill.page),...drill.filter});
   void api.request<TowerEvidence>('/control-tower/evidence/'+drill.metric.key+'?'+query).then(data=>{if(ticket===evidenceEpoch.current)setEvidence(data);}).catch((e:Error)=>{if(ticket===evidenceEpoch.current)setEvidenceError(e.message);});
  }
  return()=>{evidenceEpoch.current+=1;};
 },[drill,report]);
 function open(metric:TowerMetric,filter:Record<string,string>={}){setEvidence(null);setEvidenceError('');setDetail(null);setDrill({metric,filter,page:1});}
 function change(filter:Record<string,string>,page=1){if(!drill)return;setEvidence(null);setEvidenceError('');setDetail(null);setDrill({...drill,filter,page});}
 if(!allowed)return <p>Control Tower access requires the Owner / Executive permission.</p>;
 const metrics=report?.metrics.filter(m=>m.section===section)||[];
 return <>
 <div className="page-heading"><div><p className="eyebrow">OWNER / EXECUTIVE · STEP 16</p><h1>Executive Control Tower</h1><p>Performance, financial position and exceptions from your business transactions.</p></div></div>
 <form className="panel" onSubmit={e=>{e.preventDefault();void load(start,end);}}><div className="form-grid"><FormField required label="Period start"><input required type="date" value={start} onChange={e=>setStart(e.target.value)}/></FormField><FormField required label="Period end"><input required type="date" value={end} max={report?.current_as_of} onChange={e=>setEnd(e.target.value)}/></FormField></div><FormActions><Button type="submit" disabled={busy}>Refresh control tower</Button></FormActions></form>
 {error&&<p role="alert" className="error-message">{error}</p>}{busy&&<p role="status">Loading transaction reports…</p>}
 {report&&<><p>Period: {report.starts_on} to {report.ends_on} · {report.currency} · {report.timezone} · Generated {new Date(report.generated_at).toLocaleString()}</p><p>Stock quantities, open POs and exceptions are current as of {report.current_as_of}. Financial balances are as of period end. Open a KPI to see its definition and source records.</p>
 {!report.finance_active&&<p role="status">Finance has not been activated for this company. Accounting KPIs are unavailable until opening balances are verified.</p>}
 <WorkspaceTabs label="Executive dashboards" items={Object.entries(report.sections).map(([key,label])=>({key,label}))} value={section} onChange={setSection}>
 <CardCarousel className="tower-kpis" label="Key indicators">{metrics.map(metric=><button className="panel tower-kpi" key={metric.key} type="button" onClick={()=>open(metric)}><span>{metric.label}</span><strong>{towerValue(metric,report.currency)}</strong><small>Definition and source records →</small></button>)}</CardCarousel>
 {section==='sales'&&<section className="panel"><h2>Sales performance breakdown</h2><p>Posted invoice net less credit notes. Current territory and product category; original order executive. Delivery and unattributed revenue remain included.</p><FormField label="Group sales by"><select value={dimension} onChange={e=>setDimension(e.target.value)}>{fields.map(f=><option key={f} value={f}>{human(f)}</option>)}</select></FormField><RecordTable label="Sales performance" headings={[human(dimension),'Invoiced net sales','Documents','Drill down']} rows={report.groups.filter(g=>g.dimension===dimension).sort((a,b)=>Number(b.value)-Number(a.value)).map(g=>[g.label,towerValue({...report.metrics.find(m=>m.key==='sales_revenue')!,value:g.value},report.currency),g.documents,<Button key={g.id} variant="secondary" onClick={()=>open(report.metrics.find(m=>m.key==='sales_revenue')!,g.id?{[dimension+'_id']:g.id}:{unassigned:dimension})}>View {g.label}</Button>])}/></section>}
 {metrics.map(m=><p key={m.key}><strong>{m.label}:</strong> {m.basis}</p>)}
 </WorkspaceTabs></>}
 {drill&&<RecordDialog title={detail?'Transaction · '+detail.label:drill.metric.label} onClose={()=>{setDrill(null);setDetail(null);}}>
 <p>{drill.metric.basis}</p>{Object.keys(drill.filter).length>0&&<FormActions><Button variant="secondary" onClick={()=>change({})}>All source records</Button></FormActions>}
 {evidenceError&&<p role="alert">{evidenceError}</p>}
 {detail?<><Facts value={detail}/><FormActions><Button variant="secondary" onClick={()=>setDetail(null)}>Back to records</Button>{detail.path&&<Link href={detail.path}>Open source workspace</Link>}</FormActions></>:!evidence?<p role="status">Loading source records…</p>:<>
 <p>{evidence.total} source records{drill.metric.unit==='money'?' · Contribution total '+new Intl.NumberFormat('en-IN',{style:'currency',currency:report?.currency||'INR'}).format(Number(evidence.contribution_total)):''}</p>
 {drill.metric.key==='sales_revenue'&&!drill.filter.customer_id&&evidence.customers.length>0&&<><h3>Customers in this selection</h3><RecordTable headings={['Customer','Net sales','Drill down']} rows={evidence.customers.map(c=>[c.label,new Intl.NumberFormat('en-IN',{style:'currency',currency:report?.currency||'INR'}).format(Number(c.value)),<Button key={c.id} variant="secondary" onClick={()=>change({...drill.filter,customer_id:c.id})}>View customer {c.label}</Button>])}/></>}
 <RecordTable label="KPI source records" headings={['Source','Status / category','Contribution','Transaction']} rows={evidence.items.map(row=>[row.label,human(row.status),row.value===null||row.value===undefined?'—':String(row.value),<Button key={row.id} variant="secondary" onClick={()=>setDetail(row)}>View transaction</Button>])}/>
 <FormActions><Button variant="secondary" disabled={drill.page<=1} onClick={()=>change(drill.filter,drill.page-1)}>Previous</Button><span>Page {drill.page} of {Math.max(1,Math.ceil(evidence.total/evidence.page_size))}</span><Button variant="secondary" disabled={drill.page*evidence.page_size>=evidence.total} onClick={()=>change(drill.filter,drill.page+1)}>Next</Button></FormActions>
 </>}
 </RecordDialog>}
 </>;
}
