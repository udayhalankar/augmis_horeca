import {createCommandIssuer} from '@nexahoreca/shared';
import {useEffect,useRef,useState} from 'react';
import {Text,View} from 'react-native';
import * as Crypto from 'expo-crypto';
import type {FulfilmentPlan} from '@nexahoreca/api-client';
import {api} from '../session';
import {Button,styles} from './ui';
import {NativeReferenceInput} from './reference-input';
export function NativeWaitingOrders(){
 const issuer=useRef(createCommandIssuer(Crypto.randomUUID));
 const [warehouse,setWarehouse]=useState<string|null>(null);const [rows,setRows]=useState<{id:string;reference:string;status:string;credit_status:string;fulfilment:FulfilmentPlan}[]>([]);const [revision,setRevision]=useState(0);const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [message,setMessage]=useState('');
 useEffect(()=>{if(!warehouse)return;let live=true;void api.request<{items:typeof rows}>('/commerce/admin/waiting-orders?warehouse_id='+warehouse).then(r=>{if(live)setRows(r.items);}).catch(e=>setError(e.message));return()=>{live=false;};},[warehouse,revision]);
 async function allocate(){setBusy(true);setError('');try{const r=await api.request<{items:{reference:string;status:string}[]}>('/commerce/admin/allocate-waiting','POST',{command_id:issuer.current.issue('allocate-waiting',{warehouse_id:warehouse}),warehouse_id:warehouse});issuer.current.acknowledge();setMessage(r.items.length?r.items.map(r=>r.reference+': '+r.status).join(' · '):'No order has complete usable stock and valid credit at this warehouse.');setRevision(v=>v+1);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <View style={{gap:12}}><Text style={styles.heading}>Waiting storefront orders</Text><Text>Controlled allocation uses confirmation order among orders with complete stock and valid credit. No negative stock or partial invented reservations.</Text><NativeReferenceInput resource="wms-warehouses" label="Fulfilment warehouse" value={warehouse} onChange={v=>setWarehouse(v as string|null)} disabled={busy}/><Button title="Allocate waiting orders" disabled={busy||!warehouse} onPress={()=>void allocate()}/><Button title="Refresh waiting orders" secondary disabled={busy||!warehouse} onPress={()=>setRevision(v=>v+1)}/>{!!error&&<Text style={styles.error} accessibilityRole="alert">{error}</Text>}{!!message&&<Text>{message}</Text>}{rows.map(r=><View style={styles.card} key={r.id}><Text style={styles.heading}>{r.reference}</Text><Text>{r.status} / {r.credit_status}</Text>{r.fulfilment.lines.map((l,i)=><Text key={i}>{l.product}: waiting {l.waiting} {l.uom}</Text>)}</View>)}</View>;
}
