"use client";
import {AlarmClock,ArrowDownLeft,ArrowUpRight,CalendarClock,Landmark,Package,Scale,Truck,Wallet} from 'lucide-react';
import {Metrics} from '@/components/ui/display';
import {formatMoney} from '@/lib/format';
import {RelatedDocuments} from '@/components/documents/related-documents';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {useCallback,useEffect,useRef,useState,type FormEvent} from 'react';
import {financeTabs,financeActions,type FinanceAction,type FinanceDocument,type FinanceBank,type FinanceStatement,type FinanceDashboard,type FinanceStatus,type Schema,type Page} from '@nexahoreca/api-client';
import {createCommandIssuer} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {SchemaFields,defaults} from '@/components/masters/schema-form';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import {TableHeader} from '@/components/ui/table-header';
import {RecordTable} from '@/components/ui/data-table';
import {ReferenceInput} from '@/components/ui/reference-input';
import {Button,FieldLabel,FormActions} from '@/components/ui/form';
type Row=Record<string,unknown>;
type Modal={action?:FinanceAction;record?:FinanceDocument;statement?:FinanceStatement;payment?:Row;bankLine?:string};
const text=(v:unknown)=>v===null||v===undefined?'—':String(v);
const human=(v:unknown)=>text(v).replaceAll('_',' ');
const today=()=>new Date().toLocaleDateString('en-CA');
/** Finance sections grouped by business area, in reading order. */
const FINANCE_GROUPS:[string,string[]][]=[
 ['Overview',['dashboard','approvals','exceptions']],
 ['Receivables',['customer_invoice','receipt','credit_note','refund','credit-controls']],
 ['Payables',['supplier_invoice','payments','debit_note','freight_expense']],
 ['Cash & bank',['banks','bank-statements']],
 ['Reports & compliance',['statement','aging','gst','journal']],
];
const groupedFinanceTabs=[
 ...FINANCE_GROUPS.flatMap(([group,keys])=>keys.flatMap(key=>financeTabs.filter(t=>t.key===key).map(t=>({...t,group})))),
 ...financeTabs.filter(t=>!FINANCE_GROUPS.some(([,keys])=>keys.includes(t.key))).map(t=>({...t,group:'Other'})),
];

export function FinanceWorkspace(){
 const {user}=useSession();const [status,setStatus]=useState<FinanceStatus|null>(null);const [catalog,setCatalog]=useState<FinanceAction[]>([]);const [tab,setTab]=useState('dashboard');const [docs,setDocs]=useState<FinanceDocument[]>([]);const [banks,setBanks]=useState<FinanceBank[]>([]);const [statements,setStatements]=useState<FinanceStatement[]>([]);const [rows,setRows]=useState<Row[]>([]);const [dashboard,setDashboard]=useState<FinanceDashboard|null>(null);const [page,setPage]=useState(1);const [total,setTotal]=useState(0);const [query,setQuery]=useState('');const [filter,setFilter]=useState('');const [period,setPeriod]=useState({starts_on:today().slice(0,8)+'01',ends_on:today()});const [side,setSide]=useState('ar');const [party,setParty]=useState<unknown>('');const [report,setReport]=useState<Row|null>(null);const [modal,setModal]=useState<Modal|null>(null);const [values,setValues]=useState<Row>({});const [source,setSource]=useState<FinanceDocument|null>(null);const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false);const [issuer]=useState(()=>createCommandIssuer(()=>crypto.randomUUID()));const epoch=useRef(0);
 useEffect(()=>{if(user?.permissions.includes('finance.view'))void api.request<FinanceAction[]>('/finance/catalog').then(setCatalog).catch(e=>setError(e.message));},[user]);
 const load=useCallback(async()=>{if(!user?.permissions.includes('finance.view'))return;const ticket=++epoch.current;setLoading(true);try{
  const state=await api.request<FinanceStatus>('/finance/status');if(ticket!==epoch.current)return;setStatus(state);
  if(!state.active){setLoading(false);return;}
  let path='';
  if(tab==='dashboard'||tab==='journal'){const result=await api.request<FinanceDashboard>('/finance/dashboard');if(ticket===epoch.current)setDashboard(result);if(tab==='journal')path='/finance/book-lines?unmatched=false&page='+page;}
  else if(tab==='banks'){const result=await api.request<FinanceBank[]>('/finance/banks');if(ticket===epoch.current)setBanks(result);}
  else if(tab==='bank-statements'){const result=await api.request<FinanceStatement[]>('/finance/bank-statements');if(ticket===epoch.current)setStatements(result);}
  else if(tab==='payments')path='/finance/payments';
  else if(tab==='credit-controls')path='/finance/credit-controls?page='+page;
  else if(tab==='aging')path='/finance/aging?'+new URLSearchParams({side,as_of:period.ends_on});
  else if(tab==='gst')path='/finance/gst?'+new URLSearchParams(period);
  else if(tab==='statement'){if(party&&!String(party).startsWith('unselected-reference:'))path='/finance/statement?'+new URLSearchParams({...period,party_id:String(party),side});else setRows([]);}
  else path='/finance/documents?'+new URLSearchParams({page:String(page),q:query,...(tab==='approvals'?{status:'pending_approval'}:tab==='exceptions'?{status:filter||'exceptions'}:{kind:tab}),...(filter?{status:filter}:{})});
  if(path){const result=await api.request<Page<FinanceDocument>|Row[]|Row>(path);if(ticket!==epoch.current)return;
   if(tab==='journal')setRows(result as Row[]);
   else if(['aging','gst','statement'].includes(tab)){const r=result as Row;setRows((r.items||[]) as Row[]);setReport(r);}
   else if(tab==='payments'||tab==='credit-controls'){setRows((result as Row).items as Row[]);if(tab==='credit-controls')setTotal(Number((result as Row).total));}
   else{const r=result as Page<FinanceDocument>;setDocs(r.items);setTotal(r.total);}
  }
  if(ticket===epoch.current)setError('');
 }catch(e){if(ticket===epoch.current)setError(e instanceof Error?e.message:'Finance could not be loaded.');}finally{if(ticket===epoch.current)setLoading(false);}},[user,tab,page,query,filter,period,side,party]);
 useEffect(()=>{const timer=setTimeout(()=>void load(),150);const invalidate=()=>{epoch.current+=1;};return()=>{clearTimeout(timer);invalidate();};},[load]);
 useEffect(()=>{const id=values.invoice_id;if(modal?.action?.key!=='credit-notes'||typeof id!=='string'||id.startsWith('unselected-reference:'))return;let current=true;void api.request<FinanceDocument>('/finance/documents/'+id).then(r=>{if(current)setSource(r);}).catch(e=>{if(current)setError(e.message);});return()=>{current=false;};},[values.invoice_id,modal?.action?.key]);
 function open(next:Modal){setModal(next);setError('');setSource(null);issuer.acknowledge();if(next.action){const initial=defaults(next.action.schema) as Row;for(const key of ['posted_on','paid_on'])if(key in (next.action.schema.properties||{}))initial[key]=today();if(next.record)initial.version=next.record.version;if(next.statement)initial.version=next.statement.version;if(next.payment)initial.version=next.payment.version;setValues(initial);}}
 async function save(event:FormEvent){event.preventDefault();const a=modal?.action;if(!a)return;setBusy(true);setError('');try{
  let path='/finance/'+a.key;if(modal.record)path=`/finance/documents/${modal.record.id}/${a.key}`;if(modal.payment?.review_path==='finance')path=`/finance/documents/${modal.payment.id}/review`;else if(modal.payment)path=`/finance/payments/${modal.payment.id}/review`;if(modal.statement)path=modal.bankLine?`/finance/bank-lines/${modal.bankLine}/unmatch`:`/finance/bank-statements/${modal.statement.id}/close`;
  const command_id=issuer.issue(path,values);await api.request(path,'POST',{...values,command_id});issuer.acknowledge();setModal(null);await load();
 }catch(e){setError(e instanceof Error?e.message:'Unable to save.');}finally{setBusy(false);}}
 useEffect(()=>{const id=values.customer_id;if(modal?.action?.key!=='credit-controls'||typeof id!=='string'||id.startsWith('unselected-reference:'))return;let current=true;void api.request<{values:{version:number}}>('/masters/customers/'+id).then(row=>{if(current)setValues(previous=>({...previous,version:row.values.version}));}).catch(e=>{if(current)setError(e.message);});return()=>{current=false;};},[values.customer_id,modal?.action?.key]);
 const action=(key:string)=>catalog.find(a=>a.key===key&&a.can_manage);
 const create=catalog.filter(a=>a.can_manage&&a.scope===tab&& !['document','statement','bank-line'].includes(a.scope));
 const label=financeTabs.find(t=>t.key===tab)?.label||tab;
 const schema:Schema=modal?.action?{...modal.action.schema,properties:Object.fromEntries(Object.entries(modal.action.schema.properties||{}).filter(([key])=>!(modal.action?.key==='credit-notes'&&key==='lines')))}:{};
 const detail=modal?.record;
 const reportParams=new URLSearchParams({...period,side,...(party?{party_id:String(party)}:{})});
 if(user&&!user.permissions.includes('finance.view'))return <p role="alert">You do not have permission to access this module.</p>;
 return <><div className="page-heading"><div><p className="eyebrow">FINANCE & WORKING CAPITAL</p><h1>Finance</h1><p className="muted">Shared invoices, collections, payables and stock accounting, connected to their operational sources.</p></div><Button variant="secondary" onClick={()=>void load()} disabled={loading||busy}>Refresh finance</Button></div>
 {!modal&&error&&<p role="alert" className="error-message">{error}</p>}
 {status&&!status.active?<section className="panel"><h2>Verify opening balances</h2><p>Before activation, configure the company tax details and an open financial year. Refresh verified customer credit positions and reconcile historical delivered orders, supplier payments and COD collections. Activation imports outstanding balances and stock once. Subsequent transactions post automatically.</p>{action('activate')&&<Button onClick={()=>open({action:action('activate')})}>Activate Finance</Button>}</section>:status?.active&&<WorkspaceTabs label="Finance records" items={groupedFinanceTabs} value={tab} onChange={key=>{setTab(key);setPage(1);setFilter('');setQuery('');setRows([]);setReport(null);}}><section className="panel">
 <TableHeader title={label} actions={<>{create.map(a=><Button key={a.key} onClick={()=>open({action:a})}>{a.title}</Button>)}{tab==='banks'&&['transfers','assign-bank'].map(k=>action(k)&&<Button key={k} variant="secondary" onClick={()=>open({action:action(k)})}>{action(k)!.title}</Button>)}</>}/>
 {loading&&<p role="status">Loading Finance…</p>}
 {['aging','gst','statement'].includes(tab)&&<><div className="form-grid">{tab!=='aging'&&<label>From<input type="date" value={period.starts_on} onChange={e=>setPeriod({...period,starts_on:e.target.value})}/></label>}<label>{tab==='aging'?'As of':'To'}<input type="date" value={period.ends_on} onChange={e=>setPeriod({...period,ends_on:e.target.value})}/></label>{tab!=='gst'&&<label>Account type<select value={side} onChange={e=>{setSide(e.target.value);setParty('');}}><option value="ar">Customer / receivable</option><option value="ap">Supplier / payable</option></select></label>}{tab==='statement'&&<div><FieldLabel>Customer / supplier</FieldLabel><ReferenceInput resource={side==='ar'?'fin-customers':'fin-suppliers'} label="Customer / supplier" value={party} onChange={setParty}/></div>}</div>{(tab!=='statement'||party)&&<p><a href={`/api/finance/export/${tab}?${reportParams}`}>Download {label.toLowerCase()} CSV</a></p>}</>}
 {tab==='dashboard'&&dashboard&&<><Metrics label="Working capital summary" items={[
  {label:'Accounts receivable',value:formatMoney(dashboard.ar,dashboard.currency),icon:ArrowDownLeft,tone:'info'},
  {label:'Accounts payable',value:formatMoney(dashboard.ap,dashboard.currency),icon:ArrowUpRight,tone:'violet'},
  {label:'Warehouse stock',value:formatMoney(dashboard.stock,dashboard.currency),icon:Package},
  {label:'Goods in transit',value:formatMoney(dashboard.in_transit,dashboard.currency),icon:Truck,tone:'neutral'},
  {label:'Cash & bank',value:formatMoney(dashboard.cash_bank,dashboard.currency),icon:Landmark,tone:'success'},
  {label:'Settlement clearing',value:formatMoney(dashboard.settlement_clearing,dashboard.currency),icon:Scale,tone:'neutral'},
  {label:'Working capital',value:formatMoney(dashboard.working_capital,dashboard.currency),icon:Wallet,tone:'success'},
  {label:'Overdue AR',value:formatMoney(dashboard.overdue_ar,dashboard.currency),icon:AlarmClock,tone:'danger'},
  {label:'Due AP',value:formatMoney(dashboard.due_ap,dashboard.currency),icon:CalendarClock,tone:'warning'},
 ]}/><h3>Receivable aging</h3><RecordTable headings={['Bucket','Outstanding']} rows={Object.entries(dashboard.ar_aging).map(([key,value])=>[key,value])}/><p>Stock is valued at standard cost when physical movements post. Goods on delivery vehicles remain assets until POD or warehouse return.</p></>}
 {tab==='banks'&&<RecordTable headings={['Code','Account','Kind','Last four','Book balance','Currency']} rows={banks.map(b=>[b.code,b.name,b.kind,b.account_last4||'—',b.balance,b.currency])}/>}
 {tab==='bank-statements'&&<><p>Import a complete bank statement with signed amounts: positive inflows, negative outflows. Match entries before independent closure.</p><RecordTable headings={['Reference','Period','Status','Bank closing','Book closing','Difference','Actions']} rows={statements.map(s=>[s.reference,`${s.starts_on} – ${s.ends_on}`,s.status,s.closing_balance,s.book_balance,s.difference,<Button key={s.id} variant="text" onClick={()=>open({statement:s})}>Open reconciliation</Button>])}/></>}
 {tab==='payments'&&<RecordTable headings={['Voucher','Supplier','Amount','Date','Status','Actions']} rows={rows.map(p=>[text(p.code),text(p.supplier_name),text(p.total_amount),text(p.due_on),human(p.status),p.status==='pending_approval'&&action('review')?<Button key={text(p.id)} variant="text" onClick={()=>open({payment:p,action:action('review')})}>Review payment</Button>:'—'])}/>}
 {tab==='credit-controls'&&<><p>Customer limits and holds use the shared Customer Master. Select a customer to update its limit or hold status.</p><RecordTable headings={['Customer','Limit','Outstanding','Overdue','Order exposure','Available','Hold']} rows={rows.map(r=>[text(r.name),text(r.credit_limit),text(r.outstanding),text(r.overdue),text(r.order_exposure),text(r.available_credit),r.hold?'Yes':'No'])}/><FormActions><Button variant="secondary" disabled={page===1} onClick={()=>setPage(page-1)}>Previous customers</Button><span>Page {page}</span><Button variant="secondary" disabled={page*25>=total} onClick={()=>setPage(page+1)}>Next customers</Button></FormActions></>}
 {tab==='aging'&&<><p>Outstanding {text(report?.total)} · Aging uses invoice due dates and allocations posted by the selected date. Unallocated credits remain visible in receipts and party statements.</p><RecordTable headings={['Document','Party','Due','Outstanding','Days overdue','Aging']} rows={rows.map(r=>[text(r.code),text(r.party_name),text(r.due_on),text(r.outstanding),text(r.days_overdue),text(r.bucket)])}/></>}
 {tab==='statement'&&<><p>Opening {text(report?.opening_balance)} · Closing {text(report?.closing_balance)}</p><RecordTable headings={['Date','Document','Type','Reference','Debit','Credit','Balance']} rows={rows.map(r=>[text(r.posted_on),text(r.code),human(r.kind),text(r.reference),text(r.debit),text(r.credit),text(r.balance)])}/></>}
 {tab==='gst'&&<><p>Output GST {text(report?.output_tax)} · Purchase GST {text(report?.purchase_tax)} · Eligible input balance {text(report?.input_tax_balance)} · Pending input balance {text(report?.pending_input_tax_balance)}</p><RecordTable headings={['Date','Register','Document','Party / GSTIN','Taxable','CGST','SGST','IGST','Unclassified','Verification']} rows={rows.map(r=>[text(r.posted_on),text(r.side),text(r.code),text(r.party_name)+' / '+text(r.gstin),text(r.net),text(r.cgst),text(r.sgst),text(r.igst),text(r.unclassified),text(r.verification)])}/></>}
 {tab==='journal'&&dashboard&&<><h3>Trial balance</h3><RecordTable headings={['Account','Debit','Credit']} rows={dashboard.trial_balance.map(r=>[r.name,r.debit,r.credit])}/><p>Difference: {dashboard.trial_balance_difference}</p><h3>Journal entries</h3><RecordTable headings={['Date','Account','Reference','Debit','Credit']} rows={rows.map(r=>[text(r.posted_on),text(r.account),text(r.reference),text(r.debit),text(r.credit)])}/><FormActions><Button variant="secondary" disabled={page===1} onClick={()=>setPage(page-1)}>Previous entries</Button><span>Page {page}</span><Button variant="secondary" disabled={rows.length<100} onClick={()=>setPage(page+1)}>Next entries</Button></FormActions></>}
 {!['dashboard','banks','bank-statements','payments','statement','aging','gst','journal','credit-controls'].includes(tab)&&<><div className="form-grid"><label>Search document / reference<input value={query} onChange={e=>{setQuery(e.target.value);setPage(1);}}/></label>{tab==='exceptions'&&<label>Exception status<select value={filter} onChange={e=>{setFilter(e.target.value);setPage(1);}}><option value="pending_tax">Awaiting tax verification</option><option value="needs_review">Historical source review</option></select></label>}</div><RecordTable headings={['Document','Party','Type','Date / due','Amount','Outstanding / unapplied','Status','Actions']} rows={docs.filter(d=>tab!=='exceptions'||['pending_tax','needs_review'].includes(d.status)).map(d=>[d.code,d.party_name,human(d.kind),d.posted_on+' / '+(d.due_on||'—'),d.amount+' '+d.currency,d.outstanding,human(d.status),<Button key={d.id} variant="text" onClick={()=>open({record:d})}>Open {d.code}</Button>])}/><FormActions><Button variant="secondary" disabled={page===1||loading} onClick={()=>setPage(page-1)}>Previous</Button><span>Page {page} · {total} records</span><Button variant="secondary" disabled={page*25>=total||loading} onClick={()=>setPage(page+1)}>Next</Button></FormActions></>}
 </section></WorkspaceTabs>}
 {modal&&<FormDialogFrame title={modal.action?.title||detail?.code||modal.statement?.reference||'Finance record'} busy={busy} onClose={()=>{setModal(null);setError('');}} feedback={error&&<p role="alert" className="error-message">{error}</p>} formAppearance={!!modal.action}>
 {modal.action?<DialogForm onSubmit={e=>void save(e)} footer={<><FormActions><Button type="submit" disabled={busy}>Save finance record</Button><Button variant="secondary" onClick={()=>setModal(null)}>Cancel</Button></FormActions></>}>{modal.action.key==='activate'&&<p>Enter the reference to the verified opening books. Activation locks manual credit snapshots and begins automatic accounting for this company.</p>}<SchemaFields schema={schema} value={values} onChange={setValues}/>
 {modal.action.key==='credit-notes'&&<><h3>Original invoice lines</h3>{source?.data.lines?.map(line=>{const lines=(values.lines||[]) as {line_key:string;quantity:unknown}[];const existing=lines.find(l=>l.line_key===line.key);return <label key={line.key}>{line.description} · invoiced {line.quantity} {line.uom}<input aria-label={`Credit quantity ${line.description}`} type="number" min="0" max={line.quantity} step="any" value={text(existing?.quantity||0)} onChange={e=>setValues({...values,lines:[...lines.filter(l=>l.line_key!==line.key),...(Number(e.target.value)>0?[{line_key:line.key,quantity:e.target.value}]:[])]})}/></label>;})}{!source&&<p>Select an invoice to load its lines.</p>}</>}
 </DialogForm>:detail?<>{['customer_invoice','supplier_invoice','opening_ar','opening_ap'].includes(detail.kind)&&<RelatedDocuments entity="invoice" id={detail.id}/>}<p>{human(detail.kind)} · {human(detail.status)} · {detail.party_name}</p><p>{detail.amount} {detail.currency} · Outstanding / unapplied {detail.outstanding}</p>{detail.data.issue&&<p role="alert">{detail.data.issue}</p>}<p>Reference: {detail.reference} · Sales order: {detail.data.order_code||'—'}</p><FormActions>{financeActions(detail).filter(k=>action(k)).map(k=><Button key={k} onClick={()=>open({record:detail,action:action(k)})}>{action(k)!.title}</Button>)}{['customer_invoice','credit_note'].includes(detail.kind)&&detail.status==='posted'&&<a href={`/api/finance/documents/${detail.id}/print`}>Download printable invoice</a>}</FormActions>{detail.data.lines&&<RecordTable headings={['Description','Qty','Taxable value','Tax']} rows={detail.data.lines.map(l=>[l.description,l.quantity,l.net,l.tax])}/>}<h3>Allocations</h3><RecordTable headings={['Date','Amount','Reference']} rows={detail.allocations.map(a=>[a.posted_on,a.amount,a.reference])}/><h3>Audit history</h3>{detail.history.map((h,i)=><p key={i}>{human(h.kind)} · {new Date(h.at).toLocaleString()}</p>)}</>:modal.statement&&<><p>{modal.statement.starts_on} – {modal.statement.ends_on} · {modal.statement.status}</p><p>Bank closing {modal.statement.closing_balance} + outstanding book movements {modal.statement.outstanding_book_movements} = adjusted {modal.statement.adjusted_bank_balance}. Book balance {modal.statement.book_balance}; difference {modal.statement.difference}.</p><FormActions>{modal.statement.status==='open'&&['match','bank-charge','close'].filter(k=>action(k)).map(k=><Button key={k} onClick={()=>open(k==='close'?{statement:modal.statement,action:action(k)}:{action:action(k)})}>{action(k)!.title}</Button>)}</FormActions><RecordTable headings={['Date','Bank reference','Amount','Matched','Actions']} rows={modal.statement.lines.map(l=>[l.booked_on,l.reference,l.amount,l.matches.length?'Yes':'No',l.matches.length&&modal.statement?.status==='open'&&action('unmatch')?<Button key={l.id} variant="text" onClick={()=>open({statement:modal.statement,bankLine:l.id,action:action('unmatch')})}>Undo match</Button>:'—'])}/></>}
 </FormDialogFrame>}
 </>;
}
