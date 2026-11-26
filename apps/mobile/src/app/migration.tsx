import {useEffect,useState} from 'react';
import {ActivityIndicator,ScrollView,Text,View} from 'react-native';
import {Redirect} from 'expo-router';
import {api,useSession} from '../session';
import {Button,styles} from '../components/ui';
type Project={id:string;name:string;reference:string;cutover_on:string;status:string;expected:Record<string,string>;batches:{id:string;resource:string;status:string;report:{rows:number;errors:number}}[]};
type Report={ready:boolean;totals:Record<string,string>;differences:Record<string,string>;issues:string[]};
export default function Migration(){
 const {user,loading}=useSession();const [projects,setProjects]=useState<Project[]>([]);const [reports,setReports]=useState<Record<string,Report>>({});const [error,setError]=useState('');const [busy,setBusy]=useState(false);
 async function refresh(){setBusy(true);setError('');try{setProjects(await api.request<Project[]>('/migration/projects'));}catch(e){setError(e instanceof Error?e.message:'Unable to load migration.');}finally{setBusy(false);}}
 useEffect(()=>{if(user?.permissions.includes('migration.view'))void api.request<Project[]>('/migration/projects').then(setProjects).catch(e=>setError(e.message));},[user]);
 async function report(id:string){try{const result=await api.request<Report>(`/migration/projects/${id}/report`);setReports(previous=>({...previous,[id]:result}));}catch(e){setError(e instanceof Error?e.message:'Unable to reconcile.');}}
 if(loading)return <ActivityIndicator/>;if(!user)return <Redirect href="/login"/>;if(!user.permissions.includes('migration.view'))return <Text style={styles.error}>You do not have access to data migration.</Text>;
 return <ScrollView style={styles.screen} contentContainerStyle={styles.content}><Text style={styles.title}>Data migration</Text><Text>Review opening controls and import validation. Use the browser workspace to upload CSV batches and approve cutover.</Text>{!!error&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}<Button title={busy?'Refreshing…':'Refresh projects'} onPress={()=>void refresh()} disabled={busy}/>{projects.map(p=><View key={p.id} style={styles.card}><Text style={styles.heading}>{p.name}</Text><Text>{p.reference} · {p.cutover_on} · {p.status}</Text>{p.batches.map(b=><Text key={b.id}>{b.resource}: {b.report.rows} rows, {b.report.errors} errors · {b.status}</Text>)}<Button title="View reconciliation" secondary onPress={()=>void report(p.id)}/>{reports[p.id]&&<><Text>{reports[p.id].ready?'Opening controls reconcile':'Reconciliation needs attention'}</Text>{Object.entries(p.expected).map(([key,value])=><Text key={key}>{key.replaceAll('_',' ')}: expected {value}, imported {reports[p.id].totals[key]}, difference {reports[p.id].differences[key]}</Text>)}{reports[p.id].issues.map((issue,n)=><Text key={n} style={styles.error}>{issue}</Text>)}</>}</View>)}{!projects.length&&<Text>No migration project for this company.</Text>}</ScrollView>;
}
