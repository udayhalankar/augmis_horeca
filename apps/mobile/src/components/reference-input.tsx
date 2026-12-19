import {useEffect,useState} from 'react';
import {Pressable,ScrollView,Text,TextInput,View} from 'react-native';
import {referenceLookup,type Lookup} from '@nexahoreca/api-client';
import {UNSELECTED_REFERENCE} from '@nexahoreca/shared';
import {api} from '../session';
import {Button,styles} from './ui';
export function NativeReferenceInput({resource,label,value,onChange,disabled,multiple=false,loadOptions}:{loadOptions?:(query:string)=>Promise<Lookup[]>;resource?:string;label:string;value:unknown;onChange:(value:unknown)=>void;disabled?:boolean;multiple?:boolean}){
 const [open,setOpen]=useState(false);const [page,setPage]=useState(1);const [options,setOptions]=useState<Lookup[]>([]);const [known,setKnown]=useState<Lookup[]>([]);const [loaded,setLoaded]=useState('');const [error,setError]=useState('');const [more,setMore]=useState(false);const [revision,setRevision]=useState(0);
 const raw=(multiple?(Array.isArray(value)?value:[]):value?[value]:[]) as string[];const ids=raw.filter(v=>!v.startsWith(UNSELECTED_REFERENCE));const selectedKey=ids.join(',');const pending=raw.find(v=>v.startsWith(UNSELECTED_REFERENCE));const query=pending?.slice(UNSELECTED_REFERENCE.length)||'';
 const key=JSON.stringify([resource,query,page,selectedKey,revision]);const loading=key!==loaded;
 useEffect(()=>{let active=true;const timer=setTimeout(()=>{
  const get=(q:string)=>loadOptions?loadOptions(q):referenceLookup(api,resource!,q);
  void get(new URLSearchParams({q:query,page:String(page)}).toString()).then(async rows=>{
   const missing=selectedKey.split(',').filter(Boolean).filter(id=>!rows.some(r=>r.id===id));const found=await Promise.all(missing.map(id=>get(`include=${encodeURIComponent(id)}`)));
   if(!active)return;setOptions(previous=>page>1?[...new Map([...previous,...rows].map(r=>[r.id,r])).values()]:rows);setKnown(previous=>[...new Map([...previous,...rows,...found.flat()].map(r=>[r.id,r])).values()]);setMore(rows.length===50);setError(missing.some(id=>!found.flat().some(r=>r.id===id))?'The selected record is no longer available. Clear it and select an existing record.':'');setLoaded(key);
  }).catch((e:Error)=>{if(active){setError(e.message);setLoaded(key);}});
 },200);return()=>{active=false;clearTimeout(timer);};},[resource,loadOptions,query,page,selectedKey,key]);
 const labelOf=(r:Lookup)=>r.code===r.name?r.name:`${r.code} — ${r.name}`;
 const selected=known.find(r=>r.id===ids[0]);const visible=(error?[]:options).filter(r=>!multiple||!ids.includes(r.id));
 const message=error||(pending&&(!open||!loading&&!visible.length)?`Select an existing ${label.toLowerCase()} from the results. Unmatched text cannot be saved.`:'');
 return <View style={{gap:8}}><Text style={styles.label}>{label}</Text>{multiple&&ids.map(id=><View style={styles.row} key={id}><Text>{known.find(r=>r.id===id)?labelOf(known.find(r=>r.id===id)!):'Loading selected record…'}</Text>{!disabled&&<Button title={`Remove ${known.find(r=>r.id===id)?.name||label}`} secondary onPress={()=>onChange(raw.filter(v=>v!==id))}/>}</View>)}<View style={styles.row}><TextInput accessibilityLabel={label} accessibilityRole="combobox" accessibilityState={{expanded:open,disabled}} style={[styles.input,{flex:1}]} editable={!disabled} value={multiple?query:pending?query:selected?labelOf(selected):ids.length?'Loading selected record…':''} placeholder={`Search ${label.toLowerCase()}…`} onFocus={()=>setOpen(true)} onBlur={()=>setTimeout(()=>setOpen(false),150)} onChangeText={text=>{onChange(multiple?[...ids,...(text?[UNSELECTED_REFERENCE+text]:[])]:text?UNSELECTED_REFERENCE+text:null);setPage(1);setOpen(true);}}/>{!disabled&&(ids.length>0||pending)&&<Button title={`Clear ${label}`} secondary onPress={()=>{onChange(multiple?[]:null);setOpen(false);}}/>}</View>
 {open&&!disabled&&<View style={styles.card}>{loading?<Text>Searching…</Text>:<><ScrollView style={{maxHeight:230}} nestedScrollEnabled keyboardShouldPersistTaps="always">{visible.map(row=><Pressable key={row.id} accessibilityRole="button" disabled={row.is_active===false} onPress={()=>{onChange(multiple?[...new Set([...ids,row.id])]:row.id);setOpen(false);setPage(1);}} style={{paddingVertical:12,opacity:row.is_active===false?.5:1}}><Text>{labelOf(row)}{row.is_active===false?' (inactive)':''}</Text></Pressable>)}</ScrollView>{!visible.length&&!error&&<Text>No matching records.</Text>}{!!more&&<Button title="Load more results" secondary onPress={()=>setPage(page+1)}/>}</>}{!!error&&<Button title="Retry search" secondary onPress={()=>setRevision(revision+1)}/>}</View>}
 {message?<Text accessibilityRole="alert" style={styles.error}>{message}</Text>:null}</View>;
}
