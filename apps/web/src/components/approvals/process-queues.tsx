'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {api} from '@/lib/api';
import {ReferenceInput} from '@/components/ui/reference-input';
import {RecordTable} from '@/components/ui/data-table';
import {Button,FormActions,FieldLabel} from '@/components/ui/form';
import type {ProcessQueuePage as Queue} from '@nexahoreca/api-client';
export function ProcessQueues({onReview,revision=0}:{onReview:(id:string)=>void;revision?:number}){
 const [data,setData]=useState<Queue|null>(null);const [process,setProcess]=useState<string|null>(null);const [page,setPage]=useState(1);const [error,setError]=useState('');
 useEffect(()=>{let live=true;void api.request<Queue>('/approvals/processes?'+new URLSearchParams({process:process||'',page:String(page)})).then(r=>{if(live)setData(r);}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[process,page,revision]);
 return <section className="panel"><h2>Process approval queues</h2><p>Choose a process to review its own work. Specialist checks open their source workflow; the common inbox grants no additional approval authority.</p>{error&&<p role="alert">{error}</p>}<FieldLabel>Approval process</FieldLabel><ReferenceInput label="Approval process" value={process} onChange={v=>{setProcess(v as string|null);setPage(1);}} loadOptions={async q=>Object.entries(data?.processes||{}).filter(([key])=>key.replaceAll('_',' ').includes(new URLSearchParams(q).get('q')?.toLowerCase()||'')).map(([key,count])=>({id:key,code:String(count),name:key.replaceAll('_',' '),is_active:true}))}/><RecordTable headings={['Process','Record','Stage','Amount','Due','Review']} rows={(data?.items||[]).map(r=>[r.process.replaceAll('_',' '),r.reference,r.stage,r.amount?`${r.amount} ${r.currency}`:'Evidence review',r.due_at?new Date(r.due_at).toLocaleString():'Source policy',r.source_path.startsWith('/approvals?')?<Button key={r.id} variant="secondary" onClick={()=>onReview(r.id)}>Review {r.reference}</Button>:<Link key={r.id} href={r.source_path}>Open specialist review</Link>])}/><FormActions><Button variant="secondary" disabled={page===1} onClick={()=>setPage(page-1)}>Previous process records</Button><span>Page {page} · {data?.total||0} records</span><Button variant="secondary" disabled={!data||page*25>=data.total} onClick={()=>setPage(page+1)}>Next process records</Button></FormActions><p>As of {data?.as_of?new Date(data.as_of).toLocaleString():'Loading…'}</p></section>;
}
