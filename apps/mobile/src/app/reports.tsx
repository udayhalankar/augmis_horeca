import {useCallback,useEffect,useRef,useState} from 'react';
import {Modal,ScrollView,Text,TextInput,View} from 'react-native';
import {Redirect} from 'expo-router';
import {File,Paths} from 'expo-file-system';
import * as Crypto from 'expo-crypto';
import * as Sharing from 'expo-sharing';
import {reportCell,reportTotal,reportingQuery,type ReportCatalog,type ReportResult,type ReportRow,type ReportFilter,type ReportingFilters,type Lookup} from '@nexahoreca/api-client';
import {api,useSession} from '../session';
import {Button,styles} from '../components/ui';
import {NativeReferenceInput} from '../components/reference-input';
const human=(s:string)=>s.replaceAll('_',' ');
function applied(result:ReportResult):ReportingFilters{return {starts_on:result.date_filters.starts_on||undefined,ends_on:result.date_filters.ends_on||undefined,...Object.fromEntries(Object.entries(result.filters).map(([k,v])=>[k+'_id',v]))};}
function Filter({kind,report,value,onChange,disabled}:{kind:ReportFilter;report:string;value:string;onChange:(value:string)=>void;disabled:boolean}){
 const load=useCallback((query:string)=>api.request<Lookup[]>('/reports/lookups/'+report+'/'+kind+'?'+query),[report,kind]);
 return <NativeReferenceInput disabled={disabled} label={kind==='role'?'Responsible colleague role':kind[0].toUpperCase()+kind.slice(1)} value={value||null} onChange={value=>onChange(String(value||''))} loadOptions={load}/>;
}
async function share(blob:Blob,format:string,name:string){
 if(!await Sharing.isAvailableAsync())throw new Error('File sharing is unavailable on this device.');
 const file=new File(Paths.cache,'report-'+Crypto.randomUUID()+'.'+format);
 try{const bytes=await new Promise<ArrayBuffer>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>reader.result instanceof ArrayBuffer?resolve(reader.result):reject(new Error('Unable to read export.'));reader.onerror=()=>reject(new Error('Unable to read export.'));reader.readAsArrayBuffer(blob);});file.write(new Uint8Array(bytes));await Sharing.shareAsync(file.uri,{mimeType:format==='csv'?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',dialogTitle:name});}
 finally{if(file.exists)file.delete();(blob as Blob&{close?:()=>void}).close?.();}
}
export default function Reports(){
 const {user,loading}=useSession();const epoch=useRef(0);const [catalog,setCatalog]=useState<ReportCatalog|null>(null);const [key,setKey]=useState('');
 const [draft,setDraft]=useState<ReportingFilters>({});const [group,setGroup]=useState('');const [result,setResult]=useState<ReportResult|null>(null);const [detail,setDetail]=useState<ReportRow|null>(null);
 const [busy,setBusy]=useState(false);const [exporting,setExporting]=useState(false);const [error,setError]=useState('');
 const allowed=!!user?.permissions.includes('reports.view');const definition=catalog?.reports.find(r=>r.key===key);
 useEffect(()=>{let live=true;if(allowed)void api.request<ReportCatalog>('/reports/catalog').then(data=>{if(!live)return;setCatalog(data);setKey(data.reports[0]?.key||'');}).catch((e:Error)=>{if(live)setError(e.message);});return()=>{live=false;};},[allowed]);
 const load=useCallback(async(key:string,filters:ReportingFilters={},group_by='',page=1)=>{
  const ticket=++epoch.current;setBusy(true);setError('');setDetail(null);setResult(null);
  try{const query=reportingQuery(filters);query.set('page',String(page));if(group_by)query.set('group_by',group_by);const data=await api.request<ReportResult>('/reports/run/'+key+'?'+query);if(ticket!==epoch.current)return;setResult(data);setDraft(applied(data));setGroup(data.group_by);}
  catch(e){if(ticket===epoch.current)setError((e as Error).message);}finally{if(ticket===epoch.current)setBusy(false);}
 },[]);
 useEffect(()=>{const timer=setTimeout(()=>{if(key){setDraft({});setGroup('');void load(key);}},0);return()=>{clearTimeout(timer);epoch.current+=1;};},[key,load]);
 async function download(format:'csv'|'xlsx'){
  if(!result)return;setExporting(true);setError('');
  try{const blob=await api.request<Blob>('/reports/export/'+result.key+'/'+format+'?'+reportingQuery(applied(result)),'GET',undefined,true,true);await share(blob,format,result.title);}
  catch(e){setError((e as Error).message);}finally{setExporting(false);}
 }
 if(!loading&&!user)return <Redirect href="/login"/>;
 if(!allowed)return <View style={styles.content}><Text>Reporting access requires a reporting permission and source-module access.</Text></View>;
 const modules=[...new Set(catalog?.reports.map(r=>r.module)||[])];
 return <ScrollView style={styles.screen} contentContainerStyle={styles.content}><Text style={styles.eyebrow}>MANAGEMENT REPORTING</Text><Text style={styles.title}>Reports & Analytics</Text>
 {!!error&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}{!catalog&&!error&&<Text>Loading report catalog…</Text>}{catalog&&!catalog.reports.length&&<Text>No reports are available with your current permissions.</Text>}
 {!!definition&&<><ScrollView horizontal accessibilityLabel="Reporting functions">{modules.map(module=><Button key={module} title={module==='crm'?'CRM':human(module)} disabled={busy||exporting} secondary={definition.module!==module} onPress={()=>setKey(catalog!.reports.find(r=>r.module===module)!.key)}/>)}</ScrollView>
 <View style={styles.card}><Text style={styles.heading}>Report</Text>{catalog!.reports.filter(r=>r.module===definition.module).map(r=><Button key={r.key} title={r.title} disabled={busy||exporting} secondary={key!==r.key} onPress={()=>setKey(r.key)}/>)}<Text>{definition.basis}</Text><Text>Leave dates blank for all history through today. Empty entity filters include all accessible values.</Text>
 <Text style={styles.label}>Period start (YYYY-MM-DD)</Text><TextInput accessibilityLabel="Period start" style={styles.input} editable={!busy&&!exporting} value={draft.starts_on||''} onChangeText={value=>setDraft({...draft,starts_on:value})} maxLength={10}/><Text style={styles.label}>Period end / balance as of (YYYY-MM-DD)</Text><TextInput accessibilityLabel="Period end" style={styles.input} editable={!busy&&!exporting} value={draft.ends_on||''} onChangeText={value=>setDraft({...draft,ends_on:value})} maxLength={10}/>
 {definition.filters.map(kind=><Filter disabled={busy||exporting} key={key+kind} report={key} kind={kind} value={draft[(kind+'_id') as keyof ReportingFilters]||''} onChange={value=>setDraft({...draft,[kind+'_id']:value})}/>)}
 <Text style={styles.label}>Group by</Text><View style={styles.row}><Button secondary={group!==''} title="No grouping" disabled={busy||exporting} onPress={()=>setGroup('')}/>{definition.groups.map(g=><Button key={g} secondary={group!==g} title={human(g)} disabled={busy||exporting} onPress={()=>setGroup(g)}/>)}</View><Button title={busy?'Running report…':'Run report'} disabled={busy||exporting} onPress={()=>void load(key,draft,group)}/><Button secondary title="Full report" disabled={busy||exporting} onPress={()=>void load(key)}/></View>
 {result?.key===key&&<><View style={styles.card}><Text style={styles.heading}>{result.title}</Text><Text>{result.company_name} · {result.all_history?'All history through '+result.ends_on:result.starts_on+' to '+result.ends_on} · {result.timezone} · {result.total} rows</Text><Text>All filtered rows contribute to totals. Money is separated by currency and quantity by UOM.</Text>{result.totals.map(t=><Text key={t.key+t.partition}>{reportTotal(t)}</Text>)}<View style={styles.row}><Button title="Export CSV" disabled={exporting} secondary onPress={()=>void download('csv')}/><Button title="Export Excel" disabled={exporting} onPress={()=>void download('xlsx')}/></View><Text style={styles.small}>Exports rerun the applied filters on the latest committed data.</Text></View>
 {result.groups.map(g=><View style={styles.card} key={g.id}><Text style={styles.heading}>{g.label}</Text><Text>{g.rows} rows</Text>{g.totals.map(t=><Text key={t.key+t.partition}>{reportTotal(t)}</Text>)}</View>)}
 {result.items.map(row=><View key={row.id} style={styles.card}><Text style={styles.heading}>{String(row.reference||definition.title)}</Text>{result.columns.slice(0,5).map(col=><Text key={col.key}>{col.label}: {reportCell(row[col.key],col,result.timezone)}</Text>)}<Button secondary title="View record" onPress={()=>setDetail(row)}/></View>)}
 <View style={styles.row}><Button secondary title="Previous" disabled={result.page<=1||busy||exporting} onPress={()=>void load(key,applied(result),result.group_by,result.page-1)}/><Text>Page {result.page} of {Math.max(1,Math.ceil(result.total/result.page_size))}</Text><Button secondary title="Next" disabled={result.page*result.page_size>=result.total||busy||exporting} onPress={()=>void load(key,applied(result),result.group_by,result.page+1)}/></View></>}
 <Text style={styles.small}>Reports and CSV include every authorized matching row. Excel supports {catalog?.max_excel_rows} data rows; use CSV for larger results. PDF/print-ready output and scheduled reports are planned for later.</Text></>}
 <Modal visible={!!detail} animationType="slide" onRequestClose={()=>setDetail(null)}><ScrollView contentContainerStyle={styles.content}><Button secondary title="Close record" onPress={()=>setDetail(null)}/><Text style={styles.heading}>Report record · {String(detail?.reference||'')}</Text>{result&&detail&&result.columns.map(col=><View key={col.key}><Text style={styles.label}>{col.label}</Text><Text selectable>{reportCell(detail[col.key],col,result.timezone)}</Text></View>)}</ScrollView></Modal>
 </ScrollView>;
}
