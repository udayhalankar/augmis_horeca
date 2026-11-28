"use client";
import {KeyValues} from '@/components/ui/display';
import {LocationEvidenceReview} from '@/components/ui/location-picker';
import {RelatedDocuments} from '@/components/documents/related-documents';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {useCallback,useEffect,useRef,useState,type FormEvent} from 'react';
import {ApiError,logisticsActionAllowed,navigationUrl,type Delivery,type DeliveryRun,type LogisticsAction,type LogisticsFinance,type LogisticsKpis,type Page,type Schema} from '@nexahoreca/api-client';
import {createCommandIssuer} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {SchemaFields,defaults} from '@/components/masters/schema-form';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import {TableHeader} from '@/components/ui/table-header';
import {RecordTable} from '@/components/ui/data-table';
import {Button,FieldLabel,FormActions} from '@/components/ui/form';

type Item=Delivery|DeliveryRun|LogisticsFinance;
type Tab='deliveries'|'runs'|'collections'|'freight'|'kpis'|'handoffs';
type Modal={kind:Tab;record?:Item;action?:LogisticsAction};
const labels:Record<Tab,string>={deliveries:'Deliveries',runs:'Delivery runs',collections:'COD collections',freight:'Freight bills',kpis:'Delivery KPIs',handoffs:'Invoice & collection handoffs'};
function errorText(e:unknown){return e instanceof ApiError?[e.message,...(e.fields||[]).map(f=>`${f.field}: ${f.message}`)].join(' '):e instanceof Error?e.message:'Unable to complete this action.';}
function today(){return new Date().toLocaleDateString('en-CA');}
export function LogisticsWorkspace(){
 const {user}=useSession();const internal=!!user?.permissions.includes('logistics.all.view');
 const [tab,setTab]=useState<Tab>('runs');const [catalog,setCatalog]=useState<LogisticsAction[]>([]);const [items,setItems]=useState<Item[]>([]);const [total,setTotal]=useState(0);const [page,setPage]=useState(1);const [status,setStatus]=useState('');const [day,setDay]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [modal,setModal]=useState<Modal|null>(null);const [values,setValues]=useState<Record<string,unknown>>({});const [kpis,setKpis]=useState<LogisticsKpis|null>(null);const [handoffs,setHandoffs]=useState<Record<string,unknown>[]>([]);const [period,setPeriod]=useState({starts_on:today(),ends_on:today()});const [position,setPosition]=useState<Record<string,unknown>|null>(null);const [files,setFiles]=useState<{id:string;filename:string}[]>([]);
 const issuer=useRef(createCommandIssuer(()=>crypto.randomUUID()));
 useEffect(()=>{void api.request<LogisticsAction[]>('/logistics/catalog').then(setCatalog).catch(e=>setError(errorText(e)));},[]);
 const requestEpoch=useRef(0);
 const load=useCallback(async()=>{
  const ticket=++requestEpoch.current;setLoading(true);
  try{
   const query=new URLSearchParams({page:String(page),...(status?{status}:{}),...(tab==='runs'&&day?{day}:{})});
   const result=await api.request<LogisticsKpis|Page<Item>|Page<Record<string,unknown>>>(tab==='kpis'?`/logistics/kpis?${new URLSearchParams(period)}`:`/logistics/${tab}?${query}`);
   if(ticket!==requestEpoch.current)return;
   if(tab==='kpis')setKpis(result as LogisticsKpis);
   else if(tab==='handoffs'){const rows=result as Page<Record<string,unknown>>;setHandoffs(rows.items);setTotal(rows.total);}
   else{const rows=result as Page<Item>;setItems(rows.items);setTotal(rows.total);}
   setError('');
  }catch(e){if(ticket===requestEpoch.current)setError(errorText(e));}
  finally{if(ticket===requestEpoch.current)setLoading(false);}
 },[tab,page,status,day,period]);
 useEffect(()=>{const timer=setTimeout(()=>void load(),0);return()=>{clearTimeout(timer);requestEpoch.current+=1;};},[load]);

 function open(kind:Tab,record?:Item,action?:LogisticsAction){setModal({kind,record,action});setError('');setPosition(null);setFiles([]);issuer.current.acknowledge();if(action){const v=defaults(action.schema) as Record<string,unknown>;if(record){for(const key of Object.keys(action.schema.properties||{})){if(key in record)v[key]=(record as unknown as Record<string,unknown>)[key];}v.version=record.version;if('stops'in record&&action.schema.properties?.delivery_ids)v.delivery_ids=record.stops.map(s=>s.id);if('lines'in record&&action.schema.properties?.lines)v.lines=record.lines.map(l=>({order_line_id:l.order_line_id,quantity:action.key==='return'?l.remaining:0}));}if('planned_date'in v&&!v.planned_date)v.planned_date=today();if('run_date'in v&&!v.run_date)v.run_date=today();setValues(v);}}
 async function locate(){setBusy(true);setError('');try{const p=await new Promise<GeolocationPosition>((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,maximumAge:0,timeout:20000}));setPosition({latitude:p.coords.latitude,longitude:p.coords.longitude,accuracy_m:p.coords.accuracy,captured_at:new Date(p.timestamp).toISOString()});}catch(e){setError(errorText(e));}finally{setBusy(false);}}
 async function upload(file:Blob,kind:'photo'|'signature',name:string){if(!modal?.record)return;setBusy(true);setError('');try{const body=new FormData();body.append('file',file,name);const result=await api.request<{id:string;filename:string}>(`/logistics/deliveries/${modal.record.id}/evidence?kind=${kind}`,'POST',body);setFiles(previous=>[...previous.filter(f=>f.id!==result.id),result]);}catch(e){setError(errorText(e));}finally{setBusy(false);}}
 async function save(event:FormEvent){event.preventDefault();if(!modal?.action)return;setBusy(true);setError('');try{const a=modal.action;const body={...values,...(a.schema.properties?.position?{position}:{}),...(a.key==='pod'?{evidence_ids:files.map(f=>f.id)}:{})};let path=`/logistics/${modal.kind}`;if(modal.record){const suffix=a.key==='run-edit'?'edit':a.key;path+=`/${modal.record.id}/${suffix}`;}const command_id=issuer.current.issue(path,body);await api.request(path,'POST',{...body,command_id});issuer.current.acknowledge();setModal(null);await load();}catch(e){setError(errorText(e));}finally{setBusy(false);}}
 async function openFinanceSource(record:LogisticsFinance){
  setBusy(true);setError('');
  try{
   if(record.delivery_id)open('deliveries',await api.request<Delivery>(`/logistics/deliveries/${record.delivery_id}`));
   else if(record.run_id)open('runs',await api.request<DeliveryRun>(`/logistics/runs/${record.run_id}`));
  }catch(e){setError(errorText(e));}finally{setBusy(false);}
 }
 const create=catalog.find(a=>a.key===tab&&a.scope==='new'&&a.can_manage);
 const tabs=(internal?Object.keys(labels):['runs','deliveries']) as Tab[];
 const r=modal?.record;const a=modal?.action;
 const schema:Schema=a?{...a.schema,properties:Object.fromEntries(Object.entries(a.schema.properties||{}).filter(([key])=>!['position','lines','evidence_ids',...(a.key==='sequence'?['delivery_ids']:[])].includes(key)))}:{};
 function recordActions(kind:Tab,record:Item){const scope=kind==='runs'?'run':kind==='deliveries'?'delivery':'finance';return <div className="form-actions">{catalog.filter(a=>a.scope===scope&&a.can_manage&&logisticsActionAllowed(a.key,record.status)).map(action=><Button key={action.key} variant="secondary" onClick={()=>open(kind,record,action)}>{action.title}</Button>)}</div>;}
 return <><div className="page-heading"><div><p className="eyebrow">LOGISTICS & DELIVERY</p><h1>{internal?'Logistics':'My deliveries'}</h1><p className="muted">Plan routes, deliver packed orders and capture verified proof of delivery.</p></div><Button variant="secondary" onClick={()=>void load()} disabled={busy}>Refresh logistics</Button></div>
 {!modal&&error&&<p role="alert" className="error-message">{error}</p>}
 <WorkspaceTabs label="Logistics records" items={tabs.map(key=>({key,label:labels[key]}))} value={tab} onChange={key=>{setTab(key);setPage(1);setStatus('');}}><section className="panel">
 <TableHeader title={labels[tab]} actions={create&&<Button onClick={()=>open(tab,undefined,create)}>{create.title}</Button>}/>
 {tab==='kpis'?<><div className="form-grid"><label>From<input type="date" value={period.starts_on} onChange={e=>setPeriod({...period,starts_on:e.target.value})}/></label><label>To<input type="date" value={period.ends_on} onChange={e=>setPeriod({...period,ends_on:e.target.value})}/></label></div>{kpis&&<><RecordTable headings={['Measure','Value']} rows={Object.entries(kpis).filter(([key])=>key!=='basis').map(([key,value])=>[key.replaceAll('_',' '),value??'No qualifying records'])}/><p className="muted">{kpis.basis}</p></>}</>:tab==='handoffs'?<RecordTable headings={['When','Event','Reference','Details']} rows={handoffs.map(e=>[String(e.created_at),String(e.kind),String(e.delivery_id||e.run_id||''),<KeyValues key="details" value={e.data}/>])}/>:<>
 <div className="form-grid">{['deliveries','runs'].includes(tab)&&<label>Status<select value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}><option value="">All statuses</option>{(tab==='runs'?['planned','started','completed','cancelled']:['draft','planned','in_transit','arrived','delivered','partial','failed','returned','partial_returned','cancelled']).map(s=><option key={s}>{s}</option>)}</select></label>}{tab==='runs'&&internal&&<label>Run date<input type="date" value={day} onChange={e=>{setDay(e.target.value);setPage(1);}}/></label>}</div>
 {loading?<p>Loading records…</p>:<RecordTable label={labels[tab]} headings={tab==='runs'?['Run','Date','Driver / vehicle','Stops','Status','Open']:tab==='deliveries'?['Delivery / order','Customer','Planned date','Status','COD due / collected','Open']:['Reference','Amount','Status','Open']} rows={items.map(item=>{
 const view=<Button key={item.id} variant="text" onClick={()=>open(tab,item)}>Open {('code'in item)?item.code:item.reference}</Button>;
 if('stops'in item)return [item.code,item.run_date,`${item.driver_name} / ${item.vehicle_name}`,item.stops.length,item.status,view];
 if('lines'in item)return [`${item.code} / ${item.order_code}`,item.customer.name,item.planned_date,item.status,`${item.cod_due} / ${item.cod_collected}`,view];
 return [item.invoice_number||item.reference,item.amount,item.status,view];})}/>}</>}
 {tab!=='kpis'&&<FormActions><Button variant="secondary" disabled={page===1||loading} onClick={()=>setPage(page-1)}>Previous</Button><span>Page {page} · {total} records</span><Button variant="secondary" disabled={page*25>=total||loading} onClick={()=>setPage(page+1)}>Next</Button></FormActions>}
 </section></WorkspaceTabs>
 {modal&&<FormDialogFrame title={a?.title||(r&&'code'in r?r.code:'Record details')} busy={busy} onClose={()=>{setModal(null);setError('');}} feedback={error&&<p role="alert">{error}</p>} formAppearance={!!a}>
 {a?<DialogForm onSubmit={e=>void save(e)} footer={<><FormActions><Button type="submit" disabled={busy||!!a.schema.properties?.position&&!position}>Save {a.key==='pod'?'proof of delivery':'record'}</Button><Button variant="secondary" onClick={()=>{if(r)open(modal.kind,r);else setModal(null);}}>Cancel</Button></FormActions></>}><SchemaFields schema={schema} value={values} onChange={setValues}/>
 {a.key==='sequence'&&r&&'stops'in r&&<ol>{(values.delivery_ids as string[]||[]).map((id,index,ids)=><li key={id}>{r.stops.find(s=>s.id===id)?.customer.name} <Button variant="text" disabled={index===0} onClick={()=>{const next=[...ids];[next[index-1],next[index]]=[next[index],next[index-1]];setValues({...values,delivery_ids:next});}}>Move up</Button><Button variant="text" disabled={index===ids.length-1} onClick={()=>{const next=[...ids];[next[index+1],next[index]]=[next[index],next[index+1]];setValues({...values,delivery_ids:next});}}>Move down</Button></li>)}</ol>}
 {r&&'lines'in r&&['pod','return'].includes(a.key)&&<><p>Quantities are in each product’s base UOM. Enter zero for lines not delivered.</p>{r.lines.map((line,index)=><label key={line.order_line_id}>{line.product_name} · {line.remaining} {line.uom_code} remaining<input aria-label={`Quantity ${line.product_code}`} type="number" min="0" max={line.remaining} step="any" required value={String((values.lines as {quantity:unknown}[])?.[index]?.quantity??0)} onChange={e=>{const lines=[...(values.lines as {quantity:unknown}[])];lines[index]={...lines[index],quantity:e.target.value};setValues({...values,lines});}}/></label>)}</>}
 {a.schema.properties?.position&&<div className="panel"><Button variant="secondary" onClick={()=>void locate()}>Capture current GPS</Button><p>{position?`${position.latitude}, ${position.longitude} · accuracy ${Number(position.accuracy_m).toFixed(0)} m`:'Capture a fresh location before submitting.'}</p>{r&&'order_id'in r&&<LocationEvidenceReview deliveryId={r.id}/>}</div>}
 {a.key==='pod'&&<><FieldLabel>Delivery photo</FieldLabel><input type="file" accept="image/png,image/jpeg" capture="environment" onChange={e=>{const file=e.target.files?.[0];if(file)void upload(file,'photo',file.name);}}/><Signature onSave={blob=>void upload(blob,'signature','receiver-signature.png')}/><ul>{files.map(f=><li key={f.id}>{f.filename} <Button variant="text" onClick={()=>setFiles(files.filter(v=>v.id!==f.id))}>Remove</Button></li>)}</ul><p>A successful or partial POD needs a photo or receiver signature. Failed attempts require a reason and zero delivered quantities.</p></>}
 </DialogForm>:r&&<>
 {'stops'in r?<><p>{r.name} · {r.run_date} · {r.status}</p><p>{r.driver_name} / {r.vehicle_name} · {r.transporter_name||'Own fleet'}</p>{recordActions('runs',r)}<h3>Route sequence</h3>{r.stops.map(stop=><div className="panel" key={stop.id}><strong>{stop.sequence}. {stop.customer.name}</strong><p>{stop.code} · {stop.status}</p><Button variant="secondary" onClick={()=>open('deliveries',stop)}>Open delivery {stop.code}</Button></div>)}</>:'lines'in r?<><RelatedDocuments entity="pod" id={r.id}/><p>{r.order_code} · {r.status} · {r.customer.name}</p><p>{Object.values(r.address).filter(v=>typeof v==='string').join(', ')}</p><p>{r.customer.phone} {r.customer.email}</p><a href={navigationUrl(r.latitude,r.longitude)} target="_blank" rel="noreferrer">Navigate to customer</a>{r.collection_review_required&&<p role="status">Confirm collection terms before assigning this automatically created delivery to a run.</p>}<p>COD due {r.cod_due} {r.currency} · collected {r.cod_collected}</p>{recordActions('deliveries',r)}<RecordTable headings={['Product','Base UOM','Ordered','Delivered','Returned','Remaining']} rows={r.lines.map(l=>[l.product_name,l.uom_code,l.quantity,l.delivered,l.returned,l.remaining])}/><h3>Proof of delivery attempts</h3>{r.attempts.map(p=><div key={p.id} className="panel"><strong>{p.outcome} · {p.receiver}</strong><p>{p.reason} · {new Date(p.created_at).toLocaleString()}</p><p>GPS: {String(p.position.distance_m)} m from customer · {p.position.verified?'within radius':'outside radius'}</p>{p.evidence_ids.map(id=><a key={id} href={`/api/logistics/evidence/${id}`} target="_blank" rel="noreferrer">Open POD attachment </a>)}</div>)}<h3>Audit history</h3>{r.history.map((h,i)=><p key={i}>{h.kind} · {new Date(h.created_at).toLocaleString()}</p>)}</>:<><p>{r.invoice_number||r.reference} · {r.amount} · {r.status}</p><p>{r.tax!==undefined?`Tax: ${r.tax} · `:''}{r.method||''} · Reference: {r.reference}</p><Button variant="secondary" onClick={()=>void openFinanceSource(r)}>{r.delivery_id?'Open source delivery':'Open billed run'}</Button>{recordActions(modal.kind,r)}</>}
 </>}
 </FormDialogFrame>}
 </>;
}
function Signature({onSave}:{onSave:(blob:Blob)=>void}){
 const canvas=useRef<HTMLCanvasElement>(null);const drawing=useRef(false);const touched=useRef(false);
 return <div><p>Receiver signature</p><canvas ref={canvas} width={600} height={180} aria-label="Receiver signature pad" style={{width:'100%',maxWidth:600,border:'1px solid #bccedb',touchAction:'none',background:'white'}} onPointerDown={e=>{drawing.current=true;touched.current=true;e.currentTarget.setPointerCapture(e.pointerId);const box=e.currentTarget.getBoundingClientRect();const ctx=e.currentTarget.getContext('2d')!;ctx.beginPath();ctx.moveTo((e.clientX-box.left)*600/box.width,(e.clientY-box.top)*180/box.height);}} onPointerMove={e=>{if(!drawing.current)return;const box=e.currentTarget.getBoundingClientRect();const ctx=e.currentTarget.getContext('2d')!;ctx.lineWidth=2;ctx.lineTo((e.clientX-box.left)*600/box.width,(e.clientY-box.top)*180/box.height);ctx.stroke();}} onPointerUp={()=>{drawing.current=false;}} onPointerCancel={()=>{drawing.current=false;}}/><FormActions><Button variant="secondary" onClick={()=>{if(touched.current)canvas.current?.toBlob(blob=>{if(blob)onSave(blob);},'image/png');}}>Attach signature</Button><Button variant="text" onClick={()=>{canvas.current?.getContext('2d')?.clearRect(0,0,600,180);touched.current=false;}}>Clear signature</Button></FormActions></div>;
}
