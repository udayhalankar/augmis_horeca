import {useCallback,useEffect,useRef,useState} from 'react';
import {Modal,ScrollView,Text,TextInput,View} from 'react-native';
import {Redirect,router,type Href} from 'expo-router';
import * as Crypto from 'expo-crypto';
import type {WorkTask,WorkNotice,WorkCatalog,WorkDashboard,Lookup,Page} from '@nexahoreca/api-client';
import {createCommandIssuer} from '@nexahoreca/shared';
import {api,useSession} from '../session';
import {Button,styles} from '../components/ui';
import {NativeReferenceInput} from '../components/reference-input';
import {DueDateInput,dueInstant} from '../components/due-date-input';
const human=(v:unknown)=>String(v??'—').replaceAll('_',' ');
const when=(v:string)=>new Date(v).toLocaleString();
function Facts({value}:{value:unknown}){
 if(Array.isArray(value))return <View>{value.map((v,i)=><Facts key={i} value={v}/>)}</View>;
 if(value&&typeof value==='object')return <View>{Object.entries(value).filter(([k])=>k!=='id'&&!k.endsWith('_id')).map(([k,v])=><View key={k}><Text style={styles.label}>{human(k)}</Text><Facts value={v}/></View>)}</View>;
 return <Text>{human(value)}</Text>;
}
export default function Work(){
 const {user,loading}=useSession();const epoch=useRef(0);const [tab,setTab]=useState('mine');const [catalog,setCatalog]=useState<WorkCatalog|null>(null);const [rows,setRows]=useState<WorkTask[]>([]);const [notices,setNotices]=useState<WorkNotice[]>([]);const [dash,setDash]=useState<WorkDashboard|null>(null);const [page,setPage]=useState(1);const [total,setTotal]=useState(0);const [query,setQuery]=useState('');const [activeOnly,setActiveOnly]=useState(true);const [detail,setDetail]=useState<WorkTask|null>(null);const [modal,setModal]=useState('');const [action,setAction]=useState('comment');const [note,setNote]=useState('');const [title,setTitle]=useState('');const [description,setDescription]=useState('');const [assignee,setAssignee]=useState<unknown>(null);const [due,setDue]=useState({date:'',time:''});const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [issuer]=useState(()=>createCommandIssuer(()=>Crypto.randomUUID()));
 const load=useCallback(async()=>{const ticket=++epoch.current;try{
  const cat=await api.request<WorkCatalog>('/work/catalog');if(ticket!==epoch.current)return;setCatalog(cat);
  if(tab==='dashboard'){const result=await api.request<WorkDashboard>('/work/dashboard');if(ticket===epoch.current)setDash(result);}
  else if(tab==='notifications'){const result=await api.request<Page<WorkNotice>>('/work/notifications?page='+page);if(ticket===epoch.current){setNotices(result.items);setTotal(result.total);}}
  else{const result=await api.request<Page<WorkTask>>('/work/tasks?'+new URLSearchParams({view:tab,page:String(page),q:query,status:activeOnly?'active':''}));if(ticket===epoch.current){setRows(result.items);setTotal(result.total);}}
 }catch(e){if(ticket===epoch.current)setError(e instanceof Error?e.message:'Unable to load tasks.');}},[tab,page,query,activeOnly]);
 useEffect(()=>{const timer=setTimeout(()=>{if(user)void load();},150);const poll=setInterval(()=>{if(user)void load();},30000);return()=>{clearTimeout(timer);clearInterval(poll);epoch.current+=1;};},[user,load]);
 const taskId=modal==='action'&&action==='assign'?detail?.id:null;
 const lookup=useCallback((q:string)=>api.request<Lookup[]>('/work/lookups/users?'+q+(taskId?'&task_id='+taskId:'')),[taskId]);
 function open(name:string){issuer.acknowledge();setModal(name);setError('');setNote('');}
 async function inspect(id:string){setBusy(true);setError('');try{setDetail(await api.request<WorkTask>('/work/tasks/'+id));open('detail');}catch(e){setError(e instanceof Error?e.message:'Unable to load task.');}finally{setBusy(false);}}
 async function save(){setBusy(true);setError('');try{
  const path=modal==='create'?'/work/tasks':'/work/tasks/'+detail?.id+'/action';
  const dueAt=()=>dueInstant(due);
  const body:Record<string,unknown>=modal==='create'?{title,description,assigned_to:assignee,due_at:dueAt(),priority:'normal'}:{version:detail?.version,action,note,...(action==='assign'?{assigned_to:assignee}:{}),...(['reschedule','reopen'].includes(action)?{due_at:dueAt()}:{} )};
  const result=await api.request<WorkTask>(path,'POST',{...body,command_id:issuer.issue(path,body)});issuer.acknowledge();if(modal==='action'){setDetail(result);setModal('detail');}else setModal('');await load();
 }catch(e){setError(e instanceof Error?e.message:'Unable to save task.');}finally{setBusy(false);}}
 async function markRead(n:WorkNotice){setBusy(true);try{await api.request('/work/notifications/'+n.id+'/read','POST',{command_id:Crypto.randomUUID()});await load();}catch(e){setError(e instanceof Error?e.message:'Unable to update notification.');}finally{setBusy(false);}}
 if(loading)return <View style={styles.content}><Text>Loading…</Text></View>;
 if(!user)return <Redirect href="/login"/>;
 if(!user.permissions.includes('work.view'))return <View style={styles.content}><Text>You do not have access to this workspace.</Text></View>;
 const tabs=[['mine','My tasks'],['exceptions','Exception centre'],...(catalog?.can_manage?[['all','Team tasks']]:[]),['notifications','Notifications'],['dashboard','Dashboard']];
 return <><ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"><Text style={styles.title}>Tasks & Exceptions</Text><Text style={styles.subtitle}>Assigned work and actionable operational exceptions.</Text><View style={styles.row}>{tabs.map(([key,label])=><Button key={key} title={label} secondary={tab!==key} onPress={()=>{setTab(key);setPage(1);}}/>)}</View>{error&&!modal&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
 <Button title="Refresh" secondary disabled={busy} onPress={()=>void load()}/>{catalog?.can_manage&&<Button title="Evaluate exceptions" secondary disabled={busy} onPress={()=>{setBusy(true);void api.request('/work/evaluate','POST',{command_id:Crypto.randomUUID()}).then(()=>load()).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}/>}
 {['mine','all','exceptions'].includes(tab)&&<><TextInput accessibilityLabel="Search tasks" placeholder="Search tasks…" style={styles.input} value={query} onChangeText={v=>{setQuery(v);setPage(1);}}/><Button title={activeOnly?'Show closed tasks too':'Show active tasks only'} secondary onPress={()=>{setActiveOnly(!activeOnly);setPage(1);}}/>{user.permissions.includes('work.write')&&tab!=='exceptions'&&<Button title="Create task" onPress={()=>{setTitle('');setDescription('');setAssignee(user.id);setDue({date:'',time:''});open('create');}}/>}{rows.length===0&&<Text>No tasks in this view.</Text>}{rows.map(r=><View key={r.id} style={styles.card}><Text style={styles.heading}>{r.title}</Text><Text>{r.assignee}</Text><Text>{human(r.status)}{r.overdue?' · Overdue':''}{r.escalated_at?' · Escalated':''}</Text><Text>Due {when(r.due_at)}</Text><Button title="Open task" secondary disabled={busy} onPress={()=>void inspect(r.id)}/></View>)}</>}
 {tab==='notifications'&&<>{notices.length===0&&<Text>No notifications.</Text>}{notices.map(n=><View key={n.id} style={styles.card}><Text style={styles.heading}>{n.read_at?'':'Unread · '}{n.title}</Text><Text>{n.body}</Text><Text style={styles.small}>{when(n.created_at)} · Email {human(n.email_status)}</Text>{!n.read_at&&<Button title="Mark read" secondary disabled={busy} onPress={()=>void markRead(n)}/ >}{n.task_id?<Button title="Open task" disabled={busy} onPress={()=>void inspect(n.task_id!)}/>:<Button title="Open workspace" secondary onPress={()=>router.push(n.source_path as Href)}/>}</View>)}</>}
 {tab==='dashboard'&&dash&&<>{Object.entries(dash).filter(([k])=>k!=='by_kind').map(([k,n])=><View key={k} style={styles.card}><Text style={styles.label}>{human(k)}</Text><Text style={styles.heading}>{String(n)}</Text></View>)}<Facts value={dash.by_kind}/></>}
 {tab!=='dashboard'&&<View style={styles.row}><Button title="Previous" secondary disabled={page===1} onPress={()=>setPage(page-1)}/><Text>Page {page} · {total}</Text><Button title="Next" secondary disabled={page*25>=total} onPress={()=>setPage(page+1)}/></View>}
 </ScrollView>
 <Modal visible={!!modal} animationType="slide" onRequestClose={()=>{if(!busy)setModal('');}}><ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"><Text style={styles.title}>{modal==='detail'?detail?.title:modal==='create'?'Create task':human(action)+' task'}</Text>{!!error&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
 {modal==='detail'&&detail?<><Text>{detail.description}</Text><Text>{detail.assignee} · {human(detail.status)} · Due {when(detail.due_at)}</Text><Facts value={detail.facts}/>{!!detail.automatic&&<Text>Resolve this exception in its source workspace; evaluation closes it automatically.</Text>}{!!detail.source_path&&<Button title="Open source workspace" secondary onPress={()=>{setModal('');router.push(detail.source_path as Href);}}/>}{(user.permissions.includes('work.write')?[...(detail.status==='open'?['start']:[]),...(!detail.automatic?(['open','in_progress'].includes(detail.status)?['complete',...(detail.can_manage?['cancel']:[])]:['reopen']):[]),'comment',...(detail.can_manage&&['open','in_progress'].includes(detail.status)?['assign','reschedule',...(!detail.escalated_at?['escalate']:[])]:[])]:[]).map(a=><Button key={a} title={human(a)} secondary onPress={()=>{setAction(a);setAssignee(detail.assigned_to);setDue({date:'',time:''});open('action');}}/>)}<Text style={styles.heading}>Task history</Text>{detail.history?.map(e=><View key={e.id} style={styles.card}><Text>{human(e.action)} · {e.actor}</Text><Text>{e.note}</Text><Text style={styles.small}>{when(e.at)}</Text></View>)}</>:<>
 {modal==='create'&&<><Text style={styles.label}>Task title *</Text><TextInput accessibilityLabel="Task title" style={styles.input} value={title} onChangeText={setTitle} maxLength={240}/><Text style={styles.label}>Task description *</Text><TextInput accessibilityLabel="Task description" style={styles.input} multiline value={description} onChangeText={setDescription} maxLength={4000}/></>}
 {(modal==='create'||action==='assign')&&<NativeReferenceInput label="Assigned colleague" value={assignee} onChange={setAssignee} loadOptions={lookup}/ >}
 {(modal==='create'||['reschedule','reopen'].includes(action))&&<DueDateInput value={due} onChange={setDue}/>}
 {modal==='action'&&<><Text style={styles.label}>Task note *</Text><TextInput accessibilityLabel="Task note" style={styles.input} multiline value={note} onChangeText={setNote} maxLength={4000}/></>}
 <Button title="Save" disabled={busy} onPress={()=>void save()}/></>}
 <Button title="Close" secondary disabled={busy} onPress={()=>{setModal('');setError('');}}/>
 </ScrollView></Modal></>;
}
