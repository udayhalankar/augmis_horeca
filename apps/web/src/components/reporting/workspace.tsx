'use client';
import {CardCarousel} from '@/components/ui/card-carousel';
import {useCallback,useEffect,useId,useRef,useState} from 'react';
import Link from 'next/link';
import {reportCell,reportTotal,reportingQuery,type ReportCatalog,type ReportResult,type ReportRow,type ReportFilter,type ReportingFilters,type Lookup} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import {TableHeader} from '@/components/ui/table-header';
import {RecordTable} from '@/components/ui/data-table';
import {RecordDialog} from '@/components/ui/record-dialog';
import {ReferenceInput} from '@/components/ui/reference-input';
import {FormField} from '@/components/ui/form-field';
import {Button,FieldLabel,FormActions} from '@/components/ui/form';
const human=(s:string)=>s.replaceAll('_',' ');
function applied(result:ReportResult):ReportingFilters{return {starts_on:result.date_filters.starts_on||undefined,ends_on:result.date_filters.ends_on||undefined,...Object.fromEntries(Object.entries(result.filters).map(([k,v])=>[k+'_id',v]))};}
function Filter({kind,report,value,onChange}:{kind:ReportFilter;report:string;value:string;onChange:(value:string)=>void}){
 const id=useId();const label=kind==='role'?'Responsible colleague role':kind[0].toUpperCase()+kind.slice(1);
 const load=useCallback((query:string)=>api.request<Lookup[]>('/reports/lookups/'+report+'/'+kind+'?'+query),[report,kind]);
 return <div><FieldLabel htmlFor={id}>{label}</FieldLabel><ReferenceInput inputId={id} label={label} value={value||null} onChange={value=>onChange(String(value||''))} loadOptions={load}/></div>;
}
export function ReportingWorkspace(){
 const {user}=useSession();const epoch=useRef(0);const [catalog,setCatalog]=useState<ReportCatalog|null>(null);const [key,setKey]=useState('');
 const [draft,setDraft]=useState<ReportingFilters>({});const [group,setGroup]=useState('');const [result,setResult]=useState<ReportResult|null>(null);const [detail,setDetail]=useState<ReportRow|null>(null);
 const [busy,setBusy]=useState(false);const [exporting,setExporting]=useState(false);const [error,setError]=useState('');
 const allowed=!!user?.permissions.includes('reports.view');const definition=catalog?.reports.find(r=>r.key===key);
 useEffect(()=>{let live=true;if(allowed)void api.request<ReportCatalog>('/reports/catalog').then(data=>{if(!live)return;setCatalog(data);setKey(data.reports[0]?.key||'');}).catch((e:Error)=>{if(live)setError(e.message);});return()=>{live=false;};},[allowed]);
 const load=useCallback(async(key:string,filters:ReportingFilters={},group_by='',page=1)=>{
  const ticket=++epoch.current;setBusy(true);setError('');setDetail(null);setResult(null);
  try{const query=reportingQuery(filters);query.set('page',String(page));if(group_by)query.set('group_by',group_by);const data=await api.request<ReportResult>('/reports/run/'+key+'?'+query);if(ticket!==epoch.current)return;setResult(data);setDraft(applied(data));setGroup(data.group_by);}
  catch(e){if(ticket===epoch.current)setError((e as Error).message);}finally{if(ticket===epoch.current)setBusy(false);}
 },[]);
 useEffect(()=>{const timer=setTimeout(()=>{if(key){setDraft({});setGroup('');void load(key);}},0);return()=>{clearTimeout(timer);epoch.current+=1;};},[key,load]);
 async function download(format:'csv'|'xlsx'){
  if(!result)return;setExporting(true);setError('');
  try{const blob=await api.request<Blob>('/reports/export/'+result.key+'/'+format+'?'+reportingQuery(applied(result)),'GET',undefined,true,true);const url=URL.createObjectURL(blob);const anchor=document.createElement('a');anchor.href=url;anchor.download='nexahoreca-'+result.key+'-'+result.starts_on+'-'+result.ends_on+'.'+format;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  catch(e){setError((e as Error).message);}finally{setExporting(false);}
 }
 if(!allowed)return <p>Reporting access requires a reporting permission and access to the source module.</p>;
 const modules=[...new Set(catalog?.reports.map(r=>r.module)||[])];
 return <><div className="page-heading"><div><p className="eyebrow">MANAGEMENT REPORTING · STEP 17</p><h1>Reports & Analytics</h1><p>Consistent business reports, filters and exports from canonical transactions.</p></div></div>
 {!!error&&<p role="alert" className="error-message">{error}</p>}{!catalog&&!error&&<p role="status">Loading report catalog…</p>}{catalog&&!catalog.reports.length&&<p>No reports are available with your current reporting and source permissions.</p>}
 {!!definition&&<WorkspaceTabs label="Reporting functions" items={modules.map(key=>({key,label:key==='crm'?'CRM':key[0].toUpperCase()+key.slice(1)}))} value={definition.module} disabled={busy||exporting} onChange={module=>setKey(catalog!.reports.find(r=>r.module===module)!.key)}>
 <section className="panel"><FormField label="Report"><select disabled={busy||exporting} value={key} onChange={e=>setKey(e.target.value)}>{catalog!.reports.filter(r=>r.module===definition.module).map(r=><option key={r.key} value={r.key}>{r.title}</option>)}</select></FormField><p>{definition.basis}</p><p>Leave dates blank for all history through today. Empty entity filters include all accessible values.</p>
 <form onSubmit={e=>{e.preventDefault();void load(key,draft,group);}}><fieldset disabled={busy||exporting}><div className="form-grid"><FormField label="Period start"><input type="date" value={draft.starts_on||''} onChange={e=>setDraft({...draft,starts_on:e.target.value})}/></FormField><FormField label="Period end / balance as of"><input type="date" value={draft.ends_on||''} onChange={e=>setDraft({...draft,ends_on:e.target.value})}/></FormField>
 {definition.filters.map(kind=><Filter key={key+kind} report={key} kind={kind} value={draft[(kind+'_id') as keyof ReportingFilters]||''} onChange={value=>setDraft({...draft,[kind+'_id']:value})}/>)}
 <FormField label="Group results by"><select value={group} onChange={e=>setGroup(e.target.value)}><option value="">No grouping</option>{definition.groups.map(g=><option key={g} value={g}>{human(g)}</option>)}</select></FormField></div><FormActions><Button type="submit">Run report</Button><Button variant="secondary" onClick={()=>void load(key)}>Full report</Button></FormActions></fieldset></form>
 </section>{busy&&<p role="status">Running report…</p>}
 {result?.key===key&&<section className="panel"><TableHeader title={result.title} actions={<><Button variant="secondary" disabled={exporting} onClick={()=>void download('csv')}>Export CSV</Button><Button disabled={exporting} onClick={()=>void download('xlsx')}>Export Excel</Button></>}/>
 <p>{result.company_name} · {result.all_history?'All history through '+result.ends_on:result.starts_on+' to '+result.ends_on} · {result.timezone} · {result.total} rows · Generated {new Date(result.generated_at).toLocaleString()}</p><p>Totals cover all filtered rows. Money is separated by currency; quantities are separated by UOM. Exports rerun these applied filters against the latest committed transactions.</p>
 <CardCarousel className="stats-grid" label="Report summary">{result.totals.map(t=><div key={t.key+t.partition} className="stat-card"><strong>{reportTotal(t)}</strong></div>)}</CardCarousel>
 {!!result.groups.length&&<><h3>Grouped results</h3><RecordTable label="Report groups" headings={[human(result.group_by),'Rows','Totals']} rows={result.groups.map(g=>[g.label,g.rows,g.totals.map(t=><div key={t.key+t.partition}>{reportTotal(t)}</div>)])}/></>}
 <RecordTable label="Report results" headings={[...result.columns.map(c=>c.label),'Details']} rows={result.items.map(row=>[...result.columns.map(c=>reportCell(row[c.key],c,result.timezone)),<Button key={row.id} variant="secondary" onClick={()=>setDetail(row)}>View record</Button>])}/>
 <FormActions><Button variant="secondary" disabled={result.page<=1||exporting} onClick={()=>void load(key,applied(result),result.group_by,result.page-1)}>Previous</Button><span>Page {result.page} of {Math.max(1,Math.ceil(result.total/result.page_size))}</span><Button variant="secondary" disabled={result.page*result.page_size>=result.total||exporting} onClick={()=>void load(key,applied(result),result.group_by,result.page+1)}>Next</Button></FormActions>
 </section>}
 <p>Reports and CSV exports include every authorized matching row. Excel supports up to {catalog?.max_excel_rows.toLocaleString('en-IN')} data rows per worksheet; use CSV for larger results. PDF/print-ready output and scheduled reports are planned for later.</p>
 </WorkspaceTabs>}
 {detail&&result&&<RecordDialog title={'Report record · '+String(detail.reference||definition?.title||'')} onClose={()=>setDetail(null)}><dl>{result.columns.map(column=><div key={column.key}><dt><strong>{column.label}</strong></dt><dd>{reportCell(detail[column.key],column,result.timezone)}</dd></div>)}</dl>{detail.path&&<Link href={detail.path}>Open source workspace</Link>}</RecordDialog>}
 </>;
}
