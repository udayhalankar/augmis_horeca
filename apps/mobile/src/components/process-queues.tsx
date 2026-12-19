import {useCallback,useEffect,useState} from 'react';
import {Text,View} from 'react-native';
import {router} from 'expo-router';
import type {ProcessQueuePage,Lookup} from '@nexahoreca/api-client';
import {api} from '../session';
import {Button,styles} from './ui';
import {NativeReferenceInput} from './reference-input';
export function NativeProcessQueues({onReview}:{onReview:(id:string)=>void}){
 const [data,setData]=useState<ProcessQueuePage|null>(null);const [process,setProcess]=useState<string|null>(null);const [page,setPage]=useState(1);const [error,setError]=useState('');
 useEffect(()=>{let live=true;void api.request<ProcessQueuePage>('/approvals/processes?'+new URLSearchParams({page:String(page),process:process||''})).then(r=>{if(live)setData(r);}).catch(e=>setError(e.message));return()=>{live=false;};},[page,process]);
 const options=useCallback(async(q:string):Promise<Lookup[]>=>{const p=new URLSearchParams(q);return Object.entries(data?.processes||{}).filter(([key])=>p.get('include')?key===p.get('include'):key.replaceAll('_',' ').includes(p.get('q')?.toLowerCase()||'')).map(([id,count])=>({id,code:String(count),name:id.replaceAll('_',' '),is_active:true}));},[data]);
 return <View style={{gap:12}}><Text style={styles.heading}>Process approval queues</Text><Text>Specialist checks retain their source controls. Shared queues grant no extra approval authority.</Text>{!!error&&<Text style={styles.error} accessibilityRole="alert">{error}</Text>}<NativeReferenceInput label="Approval process" value={process} onChange={v=>{setProcess(v as string|null);setPage(1);}} loadOptions={options}/>{data?.items.map(r=><View key={r.id} style={styles.card}><Text style={styles.heading}>{r.reference} · {r.process.replaceAll('_',' ')}</Text><Text>{r.stage} · {r.amount?r.amount+' '+r.currency:'Evidence review'}</Text><Text>{r.review_basis}</Text><Text>Due {r.due_at?new Date(r.due_at).toLocaleString():'Source policy'}</Text>{r.source_path.startsWith('/approvals?')?<Button title="Review approval" secondary onPress={()=>onReview(r.id)}/>:<Button title="Open specialist review" secondary onPress={()=>router.push(r.source_path.startsWith('/onboarding')?'/onboarding':'/procurement')}/>}</View>)}<View style={styles.row}><Button title="Previous process records" secondary disabled={page===1} onPress={()=>setPage(page-1)}/><Text>Page {page} · {data?.total||0} records</Text><Button title="Next process records" secondary disabled={!data||page*25>=data.total} onPress={()=>setPage(page+1)}/></View></View>;
}
