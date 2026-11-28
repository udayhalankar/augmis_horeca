'use client';
import {useEffect,useState,type FormEvent} from 'react';
import type {OperationRow,Schema} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {FormDialog} from '@/components/ui/form-dialog';
import {SchemaFields} from '@/components/masters/schema-form';

const policySchema:Schema={properties:{stale_after_minutes:{type:'integer',minimum:1,maximum:1440},stage_slas:{type:'array',items:{type:'object',properties:{process:{enum:['sales','purchasing']},stage:{type:'string',description:'Use the exact authoritative lifecycle stage, e.g. allocated or acknowledged.'},hours:{type:'integer',minimum:1,maximum:8760}},required:['process','stage','hours']}},note:{type:'string',minLength:5,maxLength:2000}},required:['stale_after_minutes','note']};
export function OperationsSettings({onClose,onSaved}:{onClose:()=>void;onSaved:()=>void}){
 const [values,setValues]=useState<OperationRow>({stale_after_minutes:5,stage_slas:[],note:''});const [busy,setBusy]=useState(true);const [error,setError]=useState('');
 useEffect(()=>{let live=true;void api.request<OperationRow>('/operations/policy').then(r=>{if(live)setValues({...r,note:''});}).catch((e:Error)=>{if(live)setError(e.message);}).finally(()=>{if(live)setBusy(false);});return()=>{live=false;};},[]);
 async function save(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{await api.request('/operations/policy','PUT',{...values,command_id:crypto.randomUUID()});onSaved();onClose();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <FormDialog title="Operational SLA and freshness settings" onClose={onClose} onSubmit={e=>void save(e)} busy={busy} canSubmit={typeof values.version==='number'} feedback={error&&<p role="alert">{error}</p>}><p>No stage SLA is assumed until configured. Missing source stage timestamps remain unavailable.</p><SchemaFields schema={policySchema} value={values} onChange={setValues}/></FormDialog>;
}

export function CapacityReservationForm({binId,onClose,onSaved}:{binId:string;onClose:()=>void;onSaved:()=>void}){
 const [values,setValues]=useState<OperationRow>({product_id:null,quantity:'1',source_kind:'purchase_order',source_id:null,expires_at:'',note:''});const [busy,setBusy]=useState(false);const [error,setError]=useState('');
 const schema:Schema={properties:{product_id:{reference:'products',label:'Product'},quantity:{type:'number',minimum:0,description:'Canonical product base UOM; not purchase cartons unless cartons are the base UOM.'},source_kind:{enum:['purchase_order','stock_transfer']},source_id:{reference:values.source_kind==='purchase_order'?'wms-purchase-orders':'operations-inbound-transfers',label:'Approved inbound source'},expires_at:{type:'string',format:'date-time',description:'Expiry in ISO format with timezone, e.g. 2026-12-01T18:00:00+05:30.'},note:{type:'string',minLength:5,maxLength:2000}},required:['product_id','quantity','source_kind','source_id','expires_at','note']};
 async function save(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{await api.request('/operations/capacity-reservations','POST',{...values,bin_id:binId,command_id:crypto.randomUUID()});onSaved();onClose();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <FormDialog title="Reserve incoming storage capacity" onClose={onClose} onSubmit={e=>void save(e)} busy={busy} feedback={error&&<p role="alert">{error}</p>}><p>Reserve capacity against an approved inbound source. This does not change physical stock. The server checks outstanding quantity and compatibility.</p><SchemaFields schema={schema} value={values} onChange={next=>setValues({...next,...(next.source_kind!==values.source_kind?{source_id:null}:{})})}/></FormDialog>;
}
