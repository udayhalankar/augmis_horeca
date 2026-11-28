'use client';
import {useEffect,useState} from 'react';
import {CalendarClock,CircleCheckBig,ClipboardCheck,Clock,Gavel,PauseCircle,Radio,Settings2} from 'lucide-react';
import type {AuctionAnalytics,AuctionAnalyticsRow} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable,EmptyState,Pagination} from '@/components/ui/data-table';
import {Metrics,StatusBadge} from '@/components/ui/display';
import {TableHeader} from '@/components/ui/table-header';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import {formatDateTime,humanize} from '@/lib/format';
import './dashboard.css';

const PAGE_SIZE=10;
const money=(value:unknown)=>value===null||value===undefined?'Not recorded':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(Number(value));
function Movement({row}:{row:AuctionAnalyticsRow}){
 const values=row.movements.map(p=>Number(p.net));if(!values.length)return <p className="muted">No accepted bids.</p>;
 const low=Math.min(...values),high=Math.max(...values),range=Math.max(1,high-low);
 const points=values.map((v,i)=>`${20+i*560/Math.max(1,values.length-1)},${130-(v-low)/range*110}`).join(' ');
 return <><svg className="auction-movement-chart" viewBox="0 0 600 160" role="img" aria-label={row.code+' accepted net basket price movement'}><title>{row.code}: accepted net totals by server sequence</title><polyline points={points} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/>{values.map((v,i)=><circle key={i} cx={20+i*560/Math.max(1,values.length-1)} cy={130-(v-low)/range*110} r="3.5" fill="currentColor"/>)}<text x="20" y="155">Accepted sequence · {money(low)} to {money(high)}</text></svg><DataTable label={row.code+' accepted price history'}><thead><tr><th>Sequence</th><th>Server time</th><th>Accepted net basket</th></tr></thead><tbody>{row.movements.map(p=><tr key={p.sequence}><td>{p.sequence}</td><td>{formatDateTime(p.at)}</td><td>{money(p.net)}</td></tr>)}</tbody></DataTable></>;
}

export function AuctionDashboard({onOpen,revision}:{onOpen:(id:string)=>void;revision:number}){
 const [data,setData]=useState<AuctionAnalytics|null>(null),[error,setError]=useState<unknown>(null),[reload,setReload]=useState(0),[tab,setTab]=useState('overview'),[starts,setStarts]=useState(''),[ends,setEnds]=useState(''),[kind,setKind]=useState('history'),[exporting,setExporting]=useState(false),[page,setPage]=useState(1);
 const query=new URLSearchParams({...starts?{starts_on:starts}:{},...ends?{ends_on:ends}:{}}).toString();
 useEffect(()=>{let current=true;void api.request<AuctionAnalytics>('/auctions/analytics?'+query).then(result=>{if(current){setData(result);setError(null);}}).catch(e=>{if(current){setError(e);setData(null);}});return()=>{current=false;};},[query,reload,revision]);
 async function download(format:string){setExporting(true);setError(null);try{const blob=await api.request<Blob>('/auctions/export/'+kind+'/'+format+'?'+query,'GET',undefined,true,true);const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='nexahoreca-auction-'+kind+'.'+format;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(e){setError(e);}finally{setExporting(false);}}
 const rows=(data?.items.filter(r=>tab==='pending'?r.awaiting_evaluation||r.awaiting_award_approval||r.status==='pending_approval':true)||[]).slice().sort((a,b)=>b.code.localeCompare(a.code,undefined,{numeric:true}));
 const pageCount=Math.max(1,Math.ceil(rows.length/PAGE_SIZE)),currentPage=Math.min(page,pageCount),visible=rows.slice((currentPage-1)*PAGE_SIZE,currentPage*PAGE_SIZE);
 const metric=(key:string)=>data?.metrics[key]??0;
 return <section className="panel auction-dashboard"><TableHeader title="Auction dashboard" actions={<Button variant="secondary" onClick={()=>setReload(n=>n+1)}>Refresh dashboard</Button>}/><ErrorMessage error={error}/>
 <div className="auction-dashboard-filters"><FormField label="Opening date from"><input type="date" value={starts} onChange={e=>{setStarts(e.target.value);setPage(1);}}/></FormField><FormField label="Opening date to"><input type="date" value={ends} onChange={e=>{setEnds(e.target.value);setPage(1);}}/></FormField><p className="muted">Leave dates blank for the full report. Filters use opening dates in the company timezone.{data&&<> As of {formatDateTime(data.as_of)} · {data.timezone}</>}</p></div>
 {data&&<><Metrics label="Auction summary" items={[
   {label:'Upcoming',value:metric('upcoming'),icon:CalendarClock,tone:'info'},
   {label:'Live',value:metric('live'),icon:Radio},
   {label:'Completed',value:metric('completed'),icon:CircleCheckBig,tone:'success'},
   {label:'Paused',value:metric('paused'),icon:PauseCircle,tone:'neutral'},
   {label:'Awaiting evaluation',value:metric('awaiting_evaluation'),icon:Clock,tone:'warning'},
   {label:'Awaiting award approval',value:metric('awaiting_award_approval'),icon:ClipboardCheck,tone:'warning'},
   {label:'Configuration approval',value:metric('awaiting_configuration_approval'),icon:Settings2,tone:'violet'},
   {label:'Accepted bids',value:metric('accepted_bids'),icon:Gavel,tone:'success'},
  ]}/>{Number(data.metrics.clock_pending)>0&&<p role="status" className="muted">{data.metrics.clock_pending} auction(s) await authoritative clock reconciliation. No live or closed status is inferred from a device clock.</p>}
 <WorkspaceTabs label="Auction analytics views" items={[{key:'overview',label:'Overview'},{key:'participation',label:'Supplier participation & activity'},{key:'pending',label:'Evaluation & approval queue'},{key:'savings',label:'Movement & savings'}]} value={tab} onChange={key=>{setTab(key);setPage(1);}}>
 {tab==='savings'&&<div className="auction-savings-summary"><p className="muted">{data.savings_basis}</p><dl><div><dt>Baseline-backed approved awards</dt><dd>{data.metrics.baseline_awards}</dd></div><div><dt>Baseline net</dt><dd>{money(data.metrics.baseline_net)}</dd></div><div><dt>Award net</dt><dd>{money(data.metrics.awarded_net)}</dd></div><div><dt>Negotiated savings</dt><dd className="is-positive">{money(data.metrics.negotiated_savings)} <small>({data.metrics.savings_percent??'Not measured'}%)</small></dd></div></dl></div>}
 <DataTable label="Auction dashboard records"><thead><tr><th>Auction / source</th><th>Status</th>{tab==='participation'?<><th>Suppliers / contacts invited</th><th>Qualified / confirmed</th><th>Bidding suppliers / bids</th><th>Rejected attempts</th></>:tab==='savings'?<><th>Comparable baseline</th><th>Approved net</th><th>Negotiated savings</th><th>PO</th></>:<><th>Opening</th><th>Effective closing</th><th>Outcome / queue</th></>}<th>Action</th></tr></thead><tbody>{visible.map(row=><tr key={row.id}><td><strong>{row.code}</strong> · {row.title}<small>{row.source} · {row.requisition}</small></td><td><StatusBadge status={row.status}/><small>{humanize(row.stage)} · Revision {row.revision}</small></td>{tab==='participation'?<><td>{row.invited_suppliers} / {row.invited_contacts}</td><td>{row.qualified_suppliers} / {row.confirmed_suppliers}</td><td>{row.bidding_suppliers} / {row.accepted_bids}</td><td>{row.rejected_attempts}</td></>:tab==='savings'?<><td>{money(row.negotiated_savings?.baseline)}{row.negotiated_savings?.reference&&<small>{row.negotiated_savings.reference}</small>}</td><td>{money(row.negotiated_savings?.net)}</td><td>{money(row.negotiated_savings?.amount)}{row.negotiated_savings&&` (${row.negotiated_savings.percent}%)`}</td><td>{row.po_code||'No PO'}<small>{row.po_status?humanize(row.po_status):'—'}</small></td></>:<><td>{formatDateTime(row.opens_at)}</td><td>{formatDateTime(row.effective_closes_at)}</td><td>{row.outcome?humanize(row.outcome):'—'}{row.awaiting_evaluation&&' · Evaluate'}{row.awaiting_award_approval&&' · Review award'}</td></>}<td><Button variant="text" onClick={()=>onOpen(row.id)}>View auction</Button></td></tr>)}</tbody></DataTable>
 {!rows.length&&<EmptyState>No matching auctions.</EmptyState>}
 <Pagination page={currentPage} pageCount={pageCount} total={rows.length} onPage={setPage} label="auctions"/>
 {tab==='participation'&&<p className="muted">{data.basis}</p>}
 {tab==='savings'&&visible.length>0&&<section className="auction-movements" aria-label="Accepted price movement"><h3>Accepted price movement</h3><p className="muted">Starting-price reductions are separate from baseline-backed award savings. Histories include accepted offers even if a supplier later becomes ineligible.</p><div className="auction-movement-grid">{visible.map(row=><details key={row.id}><summary>{row.code} · Accepted price movement</summary><p className="muted">Starting net {money(row.starting_net)} · Lowest accepted net {money(row.lowest_submitted_net)}</p><Movement row={row}/></details>)}</div></section>}
 </WorkspaceTabs>{data.can_export&&<div className="auction-export"><h3>Auction reports</h3><div className="auction-export-row"><FormField label="Auction export report"><select value={kind} onChange={e=>setKind(e.target.value)}><option value="history">Auction history</option><option value="comparison">Frozen evaluation comparison</option><option value="awards">Awards and PO traceability</option></select></FormField><Button variant="secondary" disabled={exporting} onClick={()=>void download('csv')}>Export auction CSV</Button><Button disabled={exporting} onClick={()=>void download('xlsx')}>Export auction Excel</Button></div><p className="muted">Exports cover all matching auctions and revisions, not just displayed rows. A comparison is exported only once an immutable evaluation exists. Repeated lot/header values are labelled; do not sum them across item rows.</p></div>}
 </>}
 </section>;
}
