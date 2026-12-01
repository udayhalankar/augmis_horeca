"use client";
import {WaitingOrders} from "./waiting-orders";
import {StockBalances} from "./stock-balances";
import {RelatedDocuments} from '@/components/documents/related-documents';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {TableHeader} from '@/components/ui/table-header';
import {RecordTable as Grid} from '@/components/ui/data-table';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { wmsActions, type Schema, type WmsAction, type WmsBalance, type WmsLedger, type WmsOperation, type WmsOrder, type WmsOrderSummary, type WmsPage, type WmsRequirement } from '@nexahoreca/api-client';
import { createCommandIssuer } from '@nexahoreca/shared';
import { api } from '@/lib/api';
import { useSession } from '@/components/session-provider';
import { ErrorMessage } from '@/components/masters/master-workspace';
import { SchemaFields, defaults, title } from '@/components/masters/schema-form';

type Tab = 'balances' | 'orders' | 'operations' | 'ledger' | 'requirements' | 'waiting';
const tabs: Tab[] = ['balances','orders','operations','ledger','requirements','waiting'];
const labels = { balances:'Stock balances', orders:'Pick & pack orders', operations:'Warehouse operations', ledger:'Inventory ledger', waiting:'Waiting orders',requirements:'Procurement requirements' };
const empty = <T,>(): WmsPage<T> => ({items:[],total:0,page:1,page_size:25});
const filters: Schema = {type:'object',properties:{product_id:{type:'string',reference:'wms-products'},warehouse_id:{type:'string',reference:'wms-warehouses'}}};

export function WmsWorkspace() {
  const { user } = useSession();
  if (!user) return <p>Loading warehouse…</p>;
  if (!user.permissions.includes('wms.view')) return <section className="panel"><h1>Warehouse access required</h1></section>;
  return <Warehouse key={`${user.company_id}:${user.id}`} actor={user.id} permissions={user.permissions} />;
}

function Warehouse({actor,permissions}: {actor:string;permissions:string[]}) {
  const [locationContext,setLocationContext]=useState<{id:string;code:string;warehouse_id:string}|null>(null);
  const [actions,setActions] = useState<WmsAction[]>([]); const [tab,setTab] = useState<Tab>('balances');
  const [balances,setBalances] = useState<WmsBalance[]>([]); const [balanceTotal,setBalanceTotal] = useState(0); const [orders,setOrders] = useState(empty<WmsOrderSummary>());
  const [operations,setOperations] = useState(empty<WmsOperation>()); const [ledger,setLedger] = useState(empty<WmsLedger>()); const [requirements,setRequirements] = useState(empty<WmsRequirement>());
  const [order,setOrder] = useState<WmsOrder|null>(null); const [operation,setOperation] = useState<WmsOperation|null>(null);
  const [action,setAction] = useState<WmsAction|null>(null); const [values,setValues] = useState<Record<string,unknown>>({});
  const [filter,setFilter] = useState<Record<string,unknown>>({}); const [q,setQ] = useState(''); const [page,setPage] = useState(1);
  const [busy,setBusy] = useState(false); const [loading,setLoading] = useState(false); const [error,setError] = useState<unknown>(null); const [message,setMessage] = useState('');
  const issuer = useRef(createCommandIssuer(() => crypto.randomUUID()));
  const loadSequence = useRef(0);
  useEffect(() => {let live=true;void api.request<WmsAction[]>('/wms/catalog').then(async definitions=>{
    if(!live)return;setActions(definitions);const params=new URLSearchParams(window.location.search);const bin=params.get('bin');const requested=params.get('action');const source=params.get('operation');const orderId=params.get('order');
    if(source){const row=await api.request<WmsOperation>('/wms/operations/'+encodeURIComponent(source));if(live){setTab('operations');setOperation(row);}}
    else if(orderId){const row=await api.request<WmsOrder>('/wms/orders/'+encodeURIComponent(orderId));if(live){setTab('orders');setOrder(row);}}
    else if(bin){const data=await api.request<{location:{id:string;code:string;warehouse_id:string}}>('/operations/storage/'+encodeURIComponent(bin));if(!live)return;setLocationContext(data.location);setFilter({warehouse_id:data.location.warehouse_id});const next=definitions.find(a=>a.key===requested&&a.scope==='new'&&a.can_manage);if(next){const initial=defaults(next.schema) as Record<string,unknown>;const key=next.key==='putaway'?'target_bin_id':next.schema.properties?.source_bin_id?'source_bin_id':'bin_id';initial[key]=bin;setTab('operations');setAction(next);setValues(initial);}else if(requested)setError(new Error('This warehouse action is unavailable with your permissions.'));}
  }).catch(e=>{if(live)setError(e);});return()=>{live=false;};},[]);
  const load = useCallback(async () => {
    if(tab==='waiting')return;
    const sequence = ++loadSequence.current;
    setLoading(true);
    try {
      const query = new URLSearchParams({page:String(page),...(filter.product_id ? {product_id:String(filter.product_id)} : {}),...(filter.warehouse_id ? {warehouse_id:String(filter.warehouse_id)} : {})});
      const result = await api.request<WmsPage<WmsBalance>|WmsPage<WmsOrderSummary|WmsOperation|WmsLedger|WmsRequirement>>(`/wms/${tab === 'balances' ? 'balances/paged' : tab}?${query}${tab === 'orders' || tab === 'balances' ? '&q='+encodeURIComponent(q) : ''}`);
      if(sequence !== loadSequence.current)return;
      if (tab === 'balances') { const r = result as WmsPage<WmsBalance>; setBalances(r.items); setBalanceTotal(r.total); }
      if (tab === 'orders') setOrders(result as WmsPage<WmsOrderSummary>);
      if (tab === 'operations') setOperations(result as WmsPage<WmsOperation>);
      if (tab === 'ledger') setLedger(result as WmsPage<WmsLedger>);
      if (tab === 'requirements') setRequirements(result as WmsPage<WmsRequirement>);
    } catch(e) {if(sequence === loadSequence.current)setError(e);} finally {if(sequence === loadSequence.current)setLoading(false);}
  },[tab,page,filter,q]);
  useEffect(() => {const sequence=loadSequence;const timer=setTimeout(()=>void load(),150);return()=>{clearTimeout(timer);sequence.current++;};},[load]);
  function choose(next:WmsAction) {
    setAction(next); setError(null); setMessage('');
    const initial = defaults(next.schema) as Record<string,unknown>;
    if (next.key === 'pick' && order) initial.reservation_ids = order.reservations.filter(r=>r.status === 'reserved').map(r=>r.id);
    if(locationContext){const key=next.key==='putaway'?'target_bin_id':next.schema.properties?.source_bin_id?'source_bin_id':'bin_id';if(next.schema.properties?.[key])initial[key]=locationContext.id;}
    setValues(initial);
  }
  async function openOrder(id:string) { setError(null); setAction(null); setOperation(null); try { setOrder(await api.request<WmsOrder>(`/wms/orders/${id}`)); } catch(e) {setError(e);} }
  async function openOperation(id:string) {setError(null);setAction(null);setOrder(null);try {setOperation(await api.request<WmsOperation>(`/wms/operations/${id}`));}catch(e){setError(e);}}
  async function run(e:FormEvent) {
    e.preventDefault(); if(!action)return; setBusy(true);setError(null);setMessage('');
    try {
      const subject = action.scope === 'orders' ? order : operation;
      const body = {...values,...(action.scope !== 'new' ? {version:subject!.version} : {})};
      const path = action.scope === 'new' ? `/wms/${action.key}` : `/wms/${action.scope}/${subject!.id}/${action.key}`;
      const command_id = issuer.current.issue(path,body);
      const result = await api.request<WmsOrder|WmsOperation>(path,'POST',{...body,command_id}); issuer.current.acknowledge();
      if (action.scope === 'orders') setOrder(result as WmsOrder); else {setOperation(result as WmsOperation);setOrder(null);}
      setAction(null);setMessage('Warehouse action recorded.');await load();
    } catch(e) {setError(e);} finally {setBusy(false);}
  }
  async function refreshRequirements() {setBusy(true);setError(null);try {const path='/wms/requirements/refresh';await api.request(path,'POST',{command_id:issuer.current.issue(path,{})});issuer.current.acknowledge();await load();}catch(e){setError(e);}finally{setBusy(false);}}
  const newActions=actions.filter(a=>a.scope==='new'&&a.can_manage);
  const currentPage = tab === 'orders' ? orders : tab === 'operations' ? operations : tab === 'ledger' ? ledger : requirements;
  const formSchema = action ? {...action.schema,properties:Object.fromEntries(Object.entries(action.schema.properties || {}).filter(([key])=>key !== 'reservation_ids'))} : {};
  return <div className="wms-workspace"><div className="page-heading"><div><span className="eyebrow">INVENTORY & OPERATIONS</span><h1>Warehouse</h1><p>Receive, inspect, reserve and fulfil from one auditable stock ledger. All quantities below use product base UOM.</p></div><button className="button-secondary" disabled={busy || loading} onClick={()=>void load()}>Refresh warehouse</button></div>
    {locationContext&&<p className="panel">Location context: <strong>{locationContext.code}</strong> · existing warehouse rules and approvals apply. <button className="button-text" onClick={()=>setLocationContext(null)}>Clear location context</button></p>}
    <WorkspaceTabs label="Warehouse views" items={tabs.filter(t=>t!=='waiting'||permissions.includes('wms.reserve')).map(t=>({key:t,label:labels[t]}))} value={tab} onChange={key=>{setTab(key);setPage(1);setQ("");setOrder(null);setOperation(null);setAction(null);setError(null);}} disabled={busy}>

    {tab==='waiting'&&<WaitingOrders/>}{!action&&error != null && <><ErrorMessage error={error} /><p>If a stock action was interrupted, retry the unchanged form. Check Operations and the ledger before entering it as a new action.</p></>}{message && <p role="status" className="success-message">{message}</p>}
    {action&&<FormDialogFrame title={action.title} onClose={()=>setAction(null)} busy={busy} feedback={<ErrorMessage error={error}/>}><DialogForm className="panel master-form" onSubmit={e=>void run(e)} footer={<><div className="form-actions"><button type="submit" disabled={busy}>Record warehouse action</button><button type="button" className="button-secondary" disabled={busy} onClick={()=>setAction(null)}>Close form</button></div></>}><p>Record completed physical work accurately. Changes are posted online and cannot be queued offline.</p><>{action.scope==='new'&&<label className="ui-operation-type">Operation type<select aria-label="Operation type" value={action.key} disabled={busy} onChange={e=>{const next=newActions.find(a=>a.key===e.target.value);if(next)choose(next);}}>{newActions.map(a=><option key={a.key} value={a.key}>{a.title}</option>)}</select></label>}</><SchemaFields schema={formSchema} value={values} onChange={setValues} disabled={busy} />
      {action.key === 'pick' && order && <fieldset><legend>Pick list · select completed picks</legend>{order.reservations.filter(r=>r.status === 'reserved').map(r=><label className="wms-check" key={r.id}><input type="checkbox" checked={((values.reservation_ids || []) as string[]).includes(r.id)} disabled={busy} onChange={e=>setValues({...values,reservation_ids:e.target.checked ? [...(values.reservation_ids as string[]),r.id] : (values.reservation_ids as string[]).filter(id=>id !== r.id)})} />{order.lines.find(l=>l.id === r.order_line_id)?.product_code} · {r.bin_code} · {r.quantity} base units</label>)}</fieldset>}
      </DialogForm></FormDialogFrame>}
    {order && <section className="panel wms-picklist"><div className="editor-heading"><div><h2>{order.code} · {title(order.status)}</h2><p>{order.customer_name}</p></div><button className="button-secondary no-print" disabled={busy} onClick={()=>void openOrder(order.id)}>Reload order</button></div>
      <Grid headings={['Product','Required','Reserved / picked','Shortage']} rows={order.lines.map(l=>[`${l.product_code} · ${l.product_name}`,l.base_quantity,l.reserved_quantity,l.shortage_quantity])} />
      <h3>Pick list & staging</h3><Grid headings={['Product','Source bin','Quantity','Status','Picker','Staging bin']} rows={order.reservations.map(r=>[order.lines.find(l=>l.id === r.order_line_id)?.product_code || '',r.bin_code,r.quantity,title(r.status),r.picker_name || 'Unassigned',r.staging_bin_code || '—'])} />
      {order.packing && <p>Packing: {String(order.packing.data.cartons)} cartons · {String(order.packing.data.weight_kg)} kg · {String(order.packing.data.packing_reference)}</p>}
      <div className="form-actions no-print">{wmsActions(actions,'orders',order.status).map(a=><button key={a.key} disabled={busy} onClick={()=>choose(a)}>{a.title}</button>)}<button className="button-secondary" onClick={()=>window.print()}>Print pick list</button></div></section>}
    {operation && <section className="panel">{operation.kind==='receiving'&&<RelatedDocuments entity="grn" id={operation.id}/>}<div className="editor-heading"><div><h2>{operation.code} · {title(operation.kind)}</h2><span className="badge">{title(operation.status)}</span><p>{operation.reference} {operation.note}</p></div><button className="button-secondary" disabled={busy} onClick={()=>void openOperation(operation.id)}>Reload operation</button></div>
      <SchemaFields schema={actions.find(a=>a.key === operation.kind)?.schema || {}} value={{...operation.data,note:operation.note}} onChange={()=>{}} disabled />
      {operation.data.expected_quantity != null && <p>Expected: {String(operation.data.expected_quantity)}{operation.kind === 'cycle-count' && <> · Counted: {String(operation.data.counted_quantity ?? 'Pending')}</>} · Variance: {String(operation.data.quantity_change ?? 'Pending')}</p>}
      {operation.kind === 'receiving' && <Grid headings={['Product','Expected','Received','Shortage','Damage']} rows={((operation.data.lines || []) as Record<string,unknown>[]).map(l=>[String(l.product_code || l.product_id),String(l.expected_quantity),String(l.received_quantity),String(l.shortage_quantity),String(l.damaged_quantity)])} />}
      {operation.data.review_note != null && <p>Review: {String(operation.data.review_note)}</p>}
      <div className="form-actions no-print">{wmsActions(actions,'operations',operation.status,operation.kind).filter(a=>a.key !== 'review').map(a=><button key={a.key} disabled={busy} onClick={()=>choose(a)}>{a.title}</button>)}</div>
      {operation.status === 'pending_approval' && <p className="wms-approval-note">Awaiting independent approval. {operation.created_by === actor ? 'A different authorized person must approve or reject this stock variance in ' : 'Approve or reject it in '}<a href="/approvals">Approvals</a>.</p>}</section>}
    {tab!=='waiting'&&<section className="panel"><TableHeader title={labels[tab]} actions={tab==='operations'&&newActions.length>0&&<button className="button-primary" disabled={busy} onClick={()=>{setOrder(null);setOperation(null);choose(newActions[0]);}}>New warehouse operation</button>}/>{['balances','ledger'].includes(tab) && <SchemaFields schema={filters} value={filter} onChange={v=>{setFilter(v);setPage(1);}} disabled={busy} />}{tab === 'orders' && <label>Search order code<input aria-label="Search order code" value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} /></label>}{tab === 'balances' && <label>Search products<input aria-label="Search stock by product code or name" placeholder="Product code or name" value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} /></label>}
      {loading && <p role="status">Loading warehouse records…</p>}
      {tab === 'balances' && <StockBalances balances={balances}/>}
      {tab === 'balances' && balanceTotal > 20 && <div className="form-actions no-print"><button className="button-secondary" disabled={page <= 1 || busy} onClick={()=>setPage(page-1)}>Previous page</button><span>Page {page} of {Math.ceil(balanceTotal/20)} · {balanceTotal} products</span><button className="button-secondary" disabled={page*20 >= balanceTotal || busy} onClick={()=>setPage(page+1)}>Next page</button></div>}
      {tab === 'orders' && <Grid headings={['Order','Customer','Status','']} rows={orders.items.map(row=>[row.code,row.customer_name,title(row.status),<button key={row.id} className="button-text" disabled={busy} onClick={()=>void openOrder(row.id)}>Open {row.code}</button>])} />}
      {tab === 'operations' && <Grid headings={['Document','Operation','Status','Reference','']} rows={operations.items.map(row=>[row.code,title(row.kind),title(row.status),row.reference,<button key={row.id} className="button-text" disabled={busy} onClick={()=>void openOperation(row.id)}>Open {row.code}</button>])} />}
      {tab === 'ledger' && <Grid headings={['Entry','When','Product','Bin / state','Document','In','Out','Reserved Δ','Balance']} rows={ledger.items.map(row=>[String(row.entry_number),new Date(row.created_at).toLocaleString(),row.product_code,`${row.bin_code} / ${title(row.bucket)}`,row.document_reference,row.quantity_in,row.quantity_out,row.reserved_delta,row.balance_after])} />}
      {tab === 'requirements' && <><p>One net stock requirement per product and warehouse combines reorder and unreserved demand without adding overlapping signals twice.</p>{permissions.includes('wms.reserve')&&<button className="button-secondary" disabled={busy} onClick={()=>void refreshRequirements()}>Refresh reorder detection</button>}<Grid headings={['Product','Warehouse','Required base quantity','Status']} rows={requirements.items.map(row=>[row.product_code,row.warehouse_name,row.quantity,title(row.status)])} /></>}
      {tab !== 'balances' && <div className="form-actions no-print"><button className="button-secondary" disabled={page <= 1 || busy} onClick={()=>setPage(page-1)}>Previous page</button><span>Page {page} · {currentPage.total} records</span><button className="button-secondary" disabled={page*25 >= currentPage.total || busy} onClick={()=>setPage(page+1)}>Next page</button></div>}
    </section>}</WorkspaceTabs></div>;
}
