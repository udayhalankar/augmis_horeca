"use client";
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {useCallback,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {AlertTriangle,Briefcase,Building2,CalendarClock,Check,Copy,Download,FileSearch,FileText,Globe,History,Hourglass,Inbox,Info,Landmark,Link2,RefreshCw,Search,Settings2,ShieldCheck,Tags,UserPlus} from 'lucide-react';
import './onboarding.css';
import {Button,FormActions} from '@/components/ui/form';
import {onboardingStatuses,onboardingDocumentLabels,supplierRecoveryKey,type OnboardingCatalog,type SupplierApplication,type SupplierCompliance,type SupplierRegistrationSettings,type SupplierExpiryAlert,type SupplierOnboardingAccount,type Page,type Schema} from '@nexahoreca/api-client';
import {createCommandIssuer,formatPostalAddress} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {SchemaFields,defaults,title} from '@/components/masters/schema-form';
import {ErrorMessage} from '@/components/masters/master-workspace';

function command(issuer:ReturnType<typeof createCommandIssuer>,path:string,body:Record<string,unknown>){return {...body,command_id:issuer.issue(path,body)};}
type Action={key:string;label:string;schema:Schema;document?:SupplierCompliance};
export function OnboardingWorkspace(){const {user}=useSession();if(!user)return <p>Loading supplier onboarding…</p>;if(!user.permissions.includes('onboarding.view'))return <p>Your role cannot view supplier applications.</p>;return <Workspace key={`${user.company_id}:${user.id}`} actor={user.id} permissions={user.permissions}/>;}
function Workspace({actor,permissions}:{actor:string;permissions:string[]}){
 const [catalog,setCatalog]=useState<OnboardingCatalog|null>(null);const [settings,setSettings]=useState<SupplierRegistrationSettings|null>(null);const [list,setList]=useState<Page<SupplierApplication>>({items:[],total:0,page:1,page_size:25});const [alerts,setAlerts]=useState<Page<SupplierExpiryAlert>>({items:[],total:0,page:1,page_size:25});
 const [record,setRecord]=useState<SupplierApplication|null>(null);const [q,setQ]=useState('');const [status,setStatus]=useState('');const [page,setPage]=useState(1);const [alertPage,setAlertPage]=useState(1);const [action,setAction]=useState<Action|null>(null);const [values,setValues]=useState<Record<string,unknown>>({});const [error,setError]=useState<unknown>(null);const [message,setMessage]=useState('');const [busy,setBusy]=useState(false);const [bank,setBank]=useState('');
 const renewalKeys=useRef<Record<string,string>>({});const issuer=useRef(createCommandIssuer(()=>crypto.randomUUID()));const can=(p:string)=>permissions.includes(p);
 const load=useCallback(async()=>{const result=await api.request<Page<SupplierApplication>>('/onboarding/applications?'+new URLSearchParams({q,status,page:String(page)}));setList(result);},[q,status,page]);
 useEffect(()=>{let active=true;const timer=setTimeout(()=>{void api.request<Page<SupplierApplication>>('/onboarding/applications?'+new URLSearchParams({q,status,page:String(page)})).then(v=>{if(active)setList(v);}).catch(e=>{if(active)setError(e);});},180);return()=>{active=false;clearTimeout(timer);};},[q,status,page]);
 useEffect(()=>{let active=true;void Promise.all([api.request<OnboardingCatalog>('/onboarding/catalog'),api.request<SupplierRegistrationSettings>('/onboarding/settings')]).then(([c,s])=>{if(active){setCatalog(c);setSettings(s);}}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[]);
 useEffect(()=>{let active=true;void api.request<Page<SupplierExpiryAlert>>('/onboarding/alerts?page='+alertPage).then(v=>{if(active)setAlerts(v);}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[alertPage,record]);
 async function run(work:()=>Promise<void>){setBusy(true);setError(null);setMessage('');try{await work();}catch(e){setError(e);}finally{setBusy(false);}}
 const open=(row:SupplierApplication)=>{setBank('');setAction(null);setRecord(row);};
 function choose(key:string,label:string,schema:Schema,document?:SupplierCompliance,prefill?:Record<string,unknown>){setAction({key,label,schema,document});setValues({...defaults(schema) as Record<string,unknown>,...prefill});setBank('');}
 async function save(){await run(async()=>{if(!action)return;const path=action.key==='settings'?'/onboarding/settings':action.document?`/onboarding/documents/${action.document.id}/verify`:`/onboarding/applications/${record!.id}/${action.key}`;
  const version=action.key==='settings'?settings?.version:action.document?.version||record?.version;
  const response=await api.request<SupplierApplication|SupplierRegistrationSettings>(path,'POST',command(issuer.current,path,{...values,version}));issuer.current.acknowledge();
  if(action.key==='settings')setSettings(response as SupplierRegistrationSettings);else setRecord(response as SupplierApplication);setAction(null);setMessage('Saved. The review history and current status have been updated.');await load();});}
 async function renew(supplierId:string){await run(async()=>{if(!settings?.is_enabled)throw new Error('Enable supplier registration before creating a revalidation application.');const supplier=await api.request<{values:{version:number}}>(`/masters/suppliers/${supplierId}`);const key=renewalKeys.current[supplierId]||supplierRecoveryKey(()=>crypto.randomUUID());renewalKeys.current[supplierId]=key;sessionStorage.setItem('supplier-receipt:'+settings.slug,key);const path=`/onboarding/suppliers/${supplierId}/renewal`;const row=await api.request<SupplierApplication>(path,'POST',command(issuer.current,path,{version:supplier.values.version,receipt_key:key,note:'Scheduled supplier revalidation'}));issuer.current.acknowledge();delete renewalKeys.current[supplierId];open(row);setMessage('Revalidation created. Open the public application and copy its private recovery key for the supplier.');await load();});}
 const stages:Action[]=!record||!catalog?[]:[
  ...(record.status==='submitted'&&can('onboarding.procurement')?[{key:'procurement',label:'Procurement review',schema:catalog.review}]:[]),
  ...(record.status==='procurement_reviewed'&&can('onboarding.finance')&&record.procurement_by!==actor?[{key:'finance',label:'Finance validation',schema:catalog.review}]:[]),
  ...(record.status==='finance_validated'&&can('onboarding.approve')&&![record.procurement_by,record.finance_by].includes(actor)?[{key:'approve',label:'Final approval',schema:catalog.approve}]:[]),
  ...(record.status==='approved'&&can('onboarding.activate')?[{key:'activate',label:'Activate supplier',schema:catalog.activate}]:[]),
  ...(!['draft','active','rejected','changes_requested'].includes(record.status)&&can('onboarding.procurement')?[{key:'request-changes',label:'Request corrections',schema:catalog.activate}]:[]),
 ];
 const STEPS=['submitted','procurement_reviewed','finance_validated','approved','active'];
 const STEP_LABEL:Record<string,string>={submitted:'Submitted',procurement_reviewed:'Procurement',finance_validated:'Finance',approved:'Approved',active:'Active'};
 const inReview=list.items.filter(r=>['submitted','procurement_reviewed','finance_validated','approved'].includes(r.status)).length;
 const regLink=settings?'/supplier-registration/'+settings.slug:'';
 const docTone=(st:string)=>st==='verified'?'ok':st==='rejected'?'bad':st==='superseded'?'off':'wait';
 return <div className="obx">
  <header className="obx-head"><div><p className="eyebrow">SUPPLIER NETWORK</p><h1>Supplier registration & onboarding</h1><p>Verify evidence, review the business, validate finance and activate approved suppliers.</p></div>
   <div className="obx-head-actions"><Link className="button-secondary" href="/procurement"><Briefcase aria-hidden="true"/>Procurement workspace</Link>{can('onboarding.manage')&&catalog&&settings&&<button className="button-secondary" onClick={()=>choose('settings','Registration settings',catalog.settings,undefined,settings as unknown as Record<string,unknown>)}><Settings2 aria-hidden="true"/>Registration settings</button>}</div></header>
  {!action&&<ErrorMessage error={error}/>}{message&&<p className="success-box" role="status">{message}</p>}

  <div className="obx-kpis">
   <div><span className="obx-kpi-icon"><Inbox aria-hidden="true"/></span><span><small>Applications</small><strong>{list.total}</strong></span></div>
   <div><span className="obx-kpi-icon is-amber"><Hourglass aria-hidden="true"/></span><span><small>In review (this page)</small><strong>{inReview}</strong></span></div>
   <div><span className={`obx-kpi-icon ${alerts.total?'is-red':'is-green'}`}><CalendarClock aria-hidden="true"/></span><span><small>Revalidation alerts</small><strong>{alerts.total}</strong></span></div>
   <div><span className={`obx-kpi-icon ${settings?.is_enabled?'is-green':'is-grey'}`}><Globe aria-hidden="true"/></span><span><small>Self-registration</small><strong>{settings?settings.is_enabled?'Open':'Closed':'…'}</strong></span></div>
  </div>

  <div className="obx-top">
   {settings&&<section className="obx-card obx-reg" aria-label="Supplier self-registration"><div className="obx-card-head"><span className="obx-badge-icon"><UserPlus aria-hidden="true"/></span><div><h2>Supplier self-registration</h2>{settings.is_enabled?<p>Suppliers complete their company details and upload documents through this public form. No staff login is required.</p>:<p>Public supplier registration is currently disabled. Enable it in Registration settings to make the supplier form available.</p>}</div></div>
    {settings.is_enabled?<><div className="obx-link"><Link2 aria-hidden="true"/><code>{typeof window!=='undefined'?window.location.origin:''}{regLink}</code><button type="button" className="button-text" onClick={()=>{void navigator.clipboard?.writeText(window.location.origin+regLink).then(()=>setMessage('Registration link copied. Share it with suppliers.'));}}><Copy aria-hidden="true"/>Copy</button></div>
     <div className="obx-actions"><Link className="button-primary" href={regLink} target="_blank" rel="noreferrer">Open supplier registration form</Link><span className="muted">Registration address: <Link href={regLink} target="_blank" rel="noreferrer">{regLink}</Link></span></div></>
     :can('onboarding.manage')&&catalog&&<div className="obx-actions"><button className="button-primary" onClick={()=>choose('settings','Registration settings',catalog.settings,undefined,settings as unknown as Record<string,unknown>)}>Configure supplier registration</button></div>}
   </section>}
   <section className="obx-card obx-alerts"><div className="obx-card-head"><span className={`obx-badge-icon ${alerts.total?'is-red':'is-green'}`}>{alerts.total?<AlertTriangle aria-hidden="true"/>:<ShieldCheck aria-hidden="true"/>}</span><div><h2>Revalidation & expiry alerts ({alerts.total})</h2>{!alerts.total&&<p>No suppliers are due for revalidation.</p>}</div></div>
    {alerts.items.map(alert=><div className={`obx-alert is-${alert.severity}`} key={alert.supplier_id}><div><strong>{alert.supplier_code} — {alert.supplier_name}</strong><span>{alert.severity==='expired'?'Expired':'Expires'} {alert.valid_until} • {alert.days_remaining} days remaining. {alert.production_eligible?'Eligible for production sourcing.':'Production RFQs and POs are blocked.'}</span></div>{can('onboarding.procurement')&&<button className="button-secondary" disabled={busy} onClick={()=>void renew(alert.supplier_id)}>Start revalidation for {alert.supplier_code}</button>}</div>)}
    {alerts.total>25&&<div className="obx-pager"><button disabled={alertPage===1} onClick={()=>setAlertPage(p=>p-1)}>Previous alerts</button><span>Page {alertPage}</span><button disabled={alertPage*25>=alerts.total} onClick={()=>setAlertPage(p=>p+1)}>Next alerts</button></div>}
   </section>
  </div>

  <div className="obx-split">
   <section className="obx-card obx-list-card"><div className="obx-list-head"><h2>Applications ({list.total})</h2><button className="button-text" disabled={busy} onClick={()=>void run(load)} aria-label="Refresh applications"><RefreshCw aria-hidden="true"/></button></div>
    <div className="obx-filters"><label className="obx-search"><Search aria-hidden="true"/><input aria-label="Search supplier applications" placeholder="Company or application code" value={q} onChange={e=>{setQ(e.target.value);setPage(1);}}/></label>
     <select aria-label="Application status" value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}><option value="">All statuses</option>{onboardingStatuses.map(s=><option key={s} value={s}>{s.replaceAll('_',' ')}</option>)}</select></div>
    <div className="obx-list">{list.items.map(row=>{const name=String(row.data.business_name||'New application');return <button className={record?.id===row.id?'selected':''} key={row.id} onClick={()=>void run(async()=>open(await api.request<SupplierApplication>('/onboarding/applications/'+row.id)))}>
     <span className="obx-avatar" aria-hidden="true">{name.charAt(0).toUpperCase()}</span><span className="obx-list-text"><strong>{name}</strong><small>{row.code} • {row.status.replaceAll('_',' ')}</small></span><span className={`obx-chip st-${row.status} is-css`} aria-hidden="true" data-label={row.status.replaceAll('_',' ')}/></button>;})}
     {!list.items.length&&<p className="obx-empty-mini">No applications match.</p>}</div>
    {list.total>25&&<div className="obx-pager"><button disabled={page===1} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page}</span><button disabled={page*25>=list.total} onClick={()=>setPage(p=>p+1)}>Next</button></div>}
   </section>

   <div className="obx-detail">{!record?<section className="obx-card obx-empty"><FileSearch aria-hidden="true"/><h2>Select an application</h2><p>Choose an application on the left to review its details, documents and approval stages.</p></section>
    :<section className="obx-card">
     <div className="obx-detail-head"><div><h2>{record.code}</h2><p><span className={`obx-chip st-${record.status}`}>{record.status.replaceAll('_',' ')}</span>{record.valid_until&&<span className="muted"> Valid through {record.valid_until}</span>}</p></div><button className="button-text" onClick={()=>void run(async()=>open(await api.request<SupplierApplication>('/onboarding/applications/'+record.id)))}><RefreshCw aria-hidden="true"/>Reload application</button></div>
     {!['draft','rejected','changes_requested'].includes(record.status)&&<ol className="obx-steps" aria-label="Approval stages">{STEPS.map((st,i)=>{const at=STEPS.indexOf(record.status);return <li key={st} className={i<at?'done':i===at?'current':''}><span>{i<at?<Check aria-hidden="true"/>:i+1}</span>{STEP_LABEL[st]}</li>;})}</ol>}
     {(stages.length>0||(record.status==='active'&&can('onboarding.procurement')&&record.supplier_id))&&<div className="obx-stage-bar"><span>Next step</span>{stages.map(stage=><button className="button-primary" key={stage.key} disabled={busy} onClick={()=>choose(stage.key,stage.label,stage.schema)}>{stage.label}</button>)}{record.status==='active'&&can('onboarding.procurement')&&record.supplier_id&&<button className="button-secondary" disabled={busy} onClick={()=>void renew(record.supplier_id!)}>Start supplier revalidation</button>}</div>}

     <h3 className="obx-sub"><Building2 aria-hidden="true"/>Business details</h3>
     <dl className="obx-fields">{Object.entries(record.data).filter(([key])=>!['category_ids','address'].includes(key)).map(([key,value])=><div key={key}><dt>{title(key)}</dt><dd>{typeof value==='boolean'?(value?'Yes':'No'):String(value||'—')}</dd></div>)}<div className="is-wide"><dt>Registered address</dt><dd>{formatPostalAddress(record.data.address as Record<string,string>||{})}</dd></div><div><dt>Bank account</dt><dd>{record.bank_account_masked||'Restricted'}</dd></div></dl>
     {can('onboarding.finance')&&can('masters.supplier_bank.view')&&<div className="obx-bank"><button className="button-secondary" disabled={busy} onClick={()=>void run(async()=>setBank((await api.request<{bank_account:string}>(`/onboarding/applications/${record.id}/bank`)).bank_account))}><Landmark aria-hidden="true"/>Reveal bank account for validation</button>{bank&&<p>Bank account: {bank} <button className="button-text" onClick={()=>setBank('')}>Hide account</button></p>}</div>}
     {!!record.duplicate_candidates?.length&&!record.supplier_id&&<div className="obx-alert is-warning"><div><strong>Possible existing supplier</strong>{record.duplicate_candidates.map(candidate=><p key={candidate.id}>{candidate.code} — {candidate.name}{can('onboarding.procurement')&&catalog&&record.status==='submitted'&&<button className="button-secondary" onClick={()=>choose('link','Link existing legal supplier',catalog.link,undefined,{supplier_id:candidate.id})}>Review link to {candidate.code}</button>}</p>)}<span>Resolve canonical identity before approval. Activation will reject duplicate masters.</span></div></div>}

     <h3 className="obx-sub"><Tags aria-hidden="true"/>Supplied product categories</h3>
     <div className="obx-cats">{record.category_names?.length?record.category_names.map(c=><span key={c}>{c}</span>):<span className="muted">Not provided</span>}</div>

     <h3 className="obx-sub"><FileText aria-hidden="true"/>Documents ({record.documents.length})</h3>
     <div className="obx-docs">{record.documents.map(doc=><div className="obx-doc" key={doc.id}><span className={`obx-doc-icon tone-${docTone(doc.status)}`}><FileText aria-hidden="true"/></span><div className="obx-doc-text"><strong>{onboardingDocumentLabels[doc.kind]}</strong><small>{doc.filename} • <span className={`obx-chip doc-${docTone(doc.status)}`}>{doc.status}</span>{doc.expires_on&&` • Expires ${doc.expires_on}`}</small>{doc.review_note&&<small className="obx-note">{doc.review_note}</small>}</div>
      <div className="obx-doc-actions"><a className="button-text" href={`/api/onboarding/documents/${doc.id}`} target="_blank" rel="noreferrer" aria-label={`Download ${doc.filename}`}><Download aria-hidden="true"/></a>{record.status==='submitted'&&doc.status!=='superseded'&&catalog&&can(doc.kind==='bank_proof'?'onboarding.finance':'onboarding.verify')&&<button className="button-secondary" onClick={()=>choose('verify','Verify '+onboardingDocumentLabels[doc.kind],catalog.verify,doc)}>Verify {onboardingDocumentLabels[doc.kind]}</button>}</div></div>)}
      {!record.documents.length&&<p className="muted">No documents uploaded.</p>}</div>

     <h3 className="obx-sub"><History aria-hidden="true"/>Review history</h3>
     <ol className="obx-timeline">{record.history.map((event,i)=><li key={i}><strong>{event.action.replaceAll('_',' ')}</strong><time>{new Date(event.created_at).toLocaleString()}</time>{event.note&&<p>{event.note}</p>}</li>)}</ol>
     <p className="obx-foot muted"><Info aria-hidden="true"/>Procurement, finance and final approval require three different authorized people. Registration does not create a login; link a Supplier-role account from Procurement after activation.</p>
    </section>}
    {action&&<FormDialogFrame title={action.label} onClose={()=>setAction(null)} busy={busy} feedback={<ErrorMessage error={error}/>}><DialogForm className="onboarding-card" aria-label={action.label} onSubmit={e=>{e.preventDefault();void save();}} footer={<><FormActions><Button variant="secondary" disabled={busy} onClick={()=>setAction(null)}>Cancel</Button><Button type="submit" disabled={busy}>Save {action.label.toLowerCase()}</Button></FormActions></>}><SchemaFields schema={action.schema} value={values} onChange={setValues} disabled={busy}/></DialogForm></FormDialogFrame>}</div></div>
 </div>;
}

export function SupplierOnboardingCard(){
 const [account,setAccount]=useState<SupplierOnboardingAccount|null>(null);const [error,setError]=useState<unknown>(null);const [busy,setBusy]=useState(false);const [key,setKey]=useState('');const issuer=useRef(createCommandIssuer(()=>crypto.randomUUID()));
 useEffect(()=>{let active=true;void api.request<SupplierOnboardingAccount>('/supplier/onboarding').then(v=>{if(active)setAccount(v);}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[]);
 async function renew(){if(!account)return;setBusy(true);try{const next=key||supplierRecoveryKey(()=>crypto.randomUUID());setKey(next);sessionStorage.setItem('supplier-receipt:'+account.registration.slug,next);const path='/supplier/onboarding/renewal';const row=await api.request<SupplierApplication>(path,'POST',command(issuer.current,path,{receipt_key:next,version:account.supplier_version,note:'Supplier revalidation request'}));issuer.current.acknowledge();sessionStorage.setItem('supplier-receipt:'+account.registration.slug,next);setAccount({...account,application:row});}catch(e){setError(e);}finally{setBusy(false);}}
 return <section className="onboarding-card"><h2>Supplier onboarding & compliance</h2><ErrorMessage error={error}/>{account&&<><p>{account.production_eligible?'Approved for production sourcing.':'New production sourcing is blocked until approval/revalidation is complete.'}</p><p>Application: {account.application?.code||'Existing approved Supplier Master'} • {account.application?.status.replaceAll('_',' ')||'approved'}{account.application?.valid_until&&` • Valid through ${account.application.valid_until}`}</p>{account.registration.is_enabled&&<>{(!account.application||['active','rejected'].includes(account.application.status))&&<button className="button-secondary" disabled={busy} onClick={()=>void renew()}>Start compliance revalidation</button>}<Link href={'/supplier-registration/'+account.registration.slug}>Open registration / resume revalidation</Link></>}</>}</section>;
}
