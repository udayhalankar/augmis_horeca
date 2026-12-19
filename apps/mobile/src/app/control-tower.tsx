import {useCallback,useEffect,useRef,useState} from 'react';
import {Modal,ScrollView,Text,TextInput,View} from 'react-native';
import {Redirect} from 'expo-router';
import {towerValue,type TowerReport,type TowerMetric,type TowerEvidence,type TowerEvidenceRow} from '@nexahoreca/api-client';
import {api,useSession} from '../session';
import {Button,styles} from '../components/ui';
type Drill={metric:TowerMetric;filter:Record<string,string>;page:number};
const human=(s:string)=>s.replaceAll('_',' ');
function Facts({value}:{value:unknown}){
 if(value===null||value===undefined)return <Text>—</Text>;
 if(Array.isArray(value))return <View>{value.map((v,i)=><Facts key={i} value={v}/>)}</View>;
 if(typeof value==='object')return <View>{Object.entries(value).filter(([k])=>k!=='id'&&k!=='path'&&k!=='source_key'&&!k.endsWith('_id')&&!k.endsWith('_ids')).map(([k,v])=><View key={k}><Text style={styles.label}>{human(k)}</Text><Facts value={v}/></View>)}</View>;
 return <Text selectable>{String(value)}</Text>;
}
export default function ControlTower(){
 const {user,loading}=useSession();const epoch=useRef(0),drillEpoch=useRef(0);
 const [report,setReport]=useState<TowerReport|null>(null),[section,setSection]=useState('commercial');
 const [start,setStart]=useState(''),[end,setEnd]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [drill,setDrill]=useState<Drill|null>(null),[evidence,setEvidence]=useState<TowerEvidence|null>(null),[detail,setDetail]=useState<TowerEvidenceRow|null>(null),[drillError,setDrillError]=useState('');
 const [dimension,setDimension]=useState('territory');
 const allowed=!!user?.permissions.includes('owner.view');
 const load=useCallback(async(starts_on='',ends_on='')=>{
  const ticket=++epoch.current;setBusy(true);setError('');setDrill(null);
  try{const data=await api.request<TowerReport>('/control-tower/report?'+new URLSearchParams({...starts_on?{starts_on}:{},...ends_on?{ends_on}:{}}));if(ticket!==epoch.current)return;setReport(data);setStart(data.starts_on);setEnd(data.ends_on);}
  catch(e){if(ticket===epoch.current){setReport(null);setError((e as Error).message);}}finally{if(ticket===epoch.current)setBusy(false);}
 },[]);
 useEffect(()=>{const timer=setTimeout(()=>{if(allowed)void load();},0);return()=>{clearTimeout(timer);epoch.current+=1;};},[allowed,load]);
 useEffect(()=>{
  const ticket=++drillEpoch.current;
  if(drill&&report)void api.request<TowerEvidence>('/control-tower/evidence/'+drill.metric.key+'?'+new URLSearchParams({starts_on:report.starts_on,ends_on:report.ends_on,page:String(drill.page),...drill.filter})).then(data=>{if(ticket===drillEpoch.current)setEvidence(data);}).catch((e:Error)=>{if(ticket===drillEpoch.current)setDrillError(e.message);});
  return()=>{drillEpoch.current+=1;};
 },[drill,report]);
 function open(metric:TowerMetric,filter:Record<string,string>={},page=1){setEvidence(null);setDetail(null);setDrillError('');setDrill({metric,filter,page});}
 if(!loading&&!user)return <Redirect href="/login"/>;
 if(!allowed)return <View style={styles.content}><Text>Control Tower access requires the Owner / Executive permission.</Text></View>;
 return <ScrollView style={styles.screen} contentContainerStyle={styles.content}><Text style={styles.eyebrow}>OWNER / EXECUTIVE</Text><Text style={styles.title}>Executive Control Tower</Text>
 <View style={styles.card}><Text style={styles.label}>Period start (YYYY-MM-DD)</Text><TextInput accessibilityLabel="Period start" style={styles.input} value={start} onChangeText={setStart} maxLength={10}/><Text style={styles.label}>Period end (YYYY-MM-DD)</Text><TextInput accessibilityLabel="Period end" style={styles.input} value={end} onChangeText={setEnd} maxLength={10}/><Button title={busy?'Loading…':'Refresh control tower'} disabled={busy} onPress={()=>void load(start,end)}/></View>
 {!!error&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
 {!!report&&<><Text style={styles.subtitle}>{report.starts_on} to {report.ends_on} · {report.currency} · {report.timezone}</Text><Text>Financial balances: period end. Physical stock, open POs and exceptions: current as of {report.current_as_of}.</Text>{!report.finance_active&&<Text>Finance is not activated. Accounting KPIs are unavailable.</Text>}
 <ScrollView horizontal accessibilityLabel="Executive dashboards">{Object.entries(report.sections).map(([key,label])=><Button key={key} title={label} secondary={key!==section} onPress={()=>setSection(key)}/>)}</ScrollView>
 {report.metrics.filter(m=>m.section===section).map(m=><View key={m.key} style={styles.card}><Text style={styles.label}>{m.label}</Text><Text style={styles.title}>{towerValue(m,report.currency)}</Text><Text>{m.basis}</Text><Button secondary title={'Source records: '+m.label} onPress={()=>open(m)}/></View>)}
 {section==='sales'&&<><Text style={styles.heading}>Sales breakdown</Text><View style={styles.row}>{['territory','executive','customer','product','category'].map(d=><Button key={d} secondary={dimension!==d} title={human(d)} onPress={()=>setDimension(d)}/>)}</View>{report.groups.filter(g=>g.dimension===dimension).map(g=><View style={styles.card} key={g.id}><Text style={styles.heading}>{g.label}</Text><Text>{towerValue({...report.metrics.find(m=>m.key==='sales_revenue')!,value:g.value},report.currency)}</Text><Button secondary title="View customers / transactions" onPress={()=>open(report.metrics.find(m=>m.key==='sales_revenue')!,g.id?{[dimension+'_id']:g.id}:{unassigned:dimension})}/></View>)}</>}
 </>}
 <Modal visible={!!drill} onRequestClose={()=>setDrill(null)} animationType="slide"><ScrollView contentContainerStyle={styles.content}><Button secondary title="Close source records" onPress={()=>setDrill(null)}/><Text style={styles.heading}>{detail?detail.label:drill?.metric.label}</Text><Text>{drill?.metric.basis}</Text>{!!drillError&&<Text style={styles.error}>{drillError}</Text>}
 {detail?<><Facts value={detail}/><Button secondary title="Back to records" onPress={()=>setDetail(null)}/></>:!evidence?<Text>Loading source records…</Text>:<><Text>{evidence.total} source records</Text>{drill?.metric.key==='sales_revenue'&&!drill.filter.customer_id&&evidence.customers.map(c=><Button key={c.id} secondary title={c.label+' · '+c.value} onPress={()=>open(drill.metric,{...drill.filter,customer_id:c.id})}/>)}{evidence.items.map(r=><View key={r.id} style={styles.card}><Text style={styles.heading}>{r.label}</Text><Text>{human(r.status)} · {String(r.value??'—')}</Text><Button secondary title="View transaction" onPress={()=>setDetail(r)}/></View>)}{!!drill&&<View style={styles.row}><Button title="Previous" secondary disabled={drill.page<=1} onPress={()=>open(drill.metric,drill.filter,drill.page-1)}/><Text>Page {drill.page}</Text><Button title="Next" secondary disabled={drill.page*25>=evidence.total} onPress={()=>open(drill.metric,drill.filter,drill.page+1)}/></View>}{drill&&Object.keys(drill.filter).length>0&&<Button secondary title="All source records" onPress={()=>open(drill.metric)}/>}</>}
 </ScrollView></Modal></ScrollView>;
}
