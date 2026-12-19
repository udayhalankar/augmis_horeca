import {useState} from 'react';
import {Text,View} from 'react-native';
import {api} from '../session';
import {Button,styles} from './ui';
export function FinancePartyStatement({supplier=false}:{supplier?:boolean}){
 const [report,setReport]=useState<{opening_balance:string;closing_balance:string;items:{id:string;posted_on:string;code:string;reference:string;debit:string;credit:string;balance:string}[]}|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);
 async function load(){setBusy(true);try{const today=new Date().toLocaleDateString('en-CA');setReport(await api.request((supplier?'/supplier':'/portal')+'/finance/statement?'+new URLSearchParams({starts_on:today.slice(0,4)+'-01-01',ends_on:today,format:'json'})));setError('');}catch(e){setError(e instanceof Error?e.message:'Statement could not be loaded.');}finally{setBusy(false);}}
 return <View style={styles.card}><Text style={styles.heading}>Account statement</Text><Button title="Load current-year account statement" secondary disabled={busy} onPress={()=>void load()}/>{!!error&&<Text accessibilityRole="alert" style={styles.error}>{error}</Text>}{!!report&&<><Text>Opening {report.opening_balance} · Closing {report.closing_balance}</Text>{report.items.map(r=><View key={r.id} style={{gap:4}}><Text>{r.posted_on} · {r.code}</Text><Text>{r.reference} · Debit {r.debit} · Credit {r.credit} · Balance {r.balance}</Text></View>)}</>}</View>;
}
