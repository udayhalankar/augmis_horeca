"use client";
import {useEffect,useId,useRef,useState,type KeyboardEvent} from 'react';
import {referenceLookup,type Lookup} from '@nexahoreca/api-client';
import {UNSELECTED_REFERENCE} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {readableText} from '@/lib/readable-text';

export function ReferenceInput({resource,value,onChange,multiple=false,disabled=false,label,required=false,loadOptions,inputId}: {
 inputId?:string;resource?:string;value:unknown;onChange:(value:unknown)=>void;multiple?:boolean;disabled?:boolean;label:string;required?:boolean;
 loadOptions?:(query:string)=>Promise<Lookup[]>;
}){
 const id=useId();const input=useRef<HTMLInputElement>(null);const container=useRef<HTMLDivElement>(null);
 const [open,setOpen]=useState(false);const [active,setActive]=useState(-1);const [page,setPage]=useState(1);const [refresh,setRefresh]=useState(0);
 const [matches,setMatches]=useState<Lookup[]>([]);const [known,setKnown]=useState<Lookup[]>([]);const [loaded,setLoaded]=useState('');const [error,setError]=useState('');const [more,setMore]=useState(false);
 const raw=(multiple?(Array.isArray(value)?value:[]):value?[value]:[]) as string[];
 const selected=raw.filter(v=>!v.startsWith(UNSELECTED_REFERENCE));const selectedKey=selected.join(',');
 const pending=raw.find(v=>v.startsWith(UNSELECTED_REFERENCE));const query=pending?.slice(UNSELECTED_REFERENCE.length)||'';
 const requestKey=JSON.stringify([resource,query,page,selectedKey,refresh]);const loading=loaded!==requestKey;
 const selectedRow=known.find(row=>row.id===selected[0]);
 const showLabel=(row:Lookup)=>readableText(row.code===row.name?row.name:`${row.code} — ${row.name}${row.is_active===false?' (inactive)':''}`);
 const visible=matches.filter(row=>!multiple||!selected.includes(row.id));
 const invalid=!!pending&&(!open||(!loading&&!error&&visible.length===0));
 const message=error||(invalid?(visible.length?`Select an existing ${label.toLowerCase()} from the results.`:`No existing ${label.toLowerCase()} matches “${query}”. Select a record from the results.`):'');
 const displayed=multiple?query:pending?query:selectedRow?showLabel(selectedRow):selected.length?'Loading selected record…':'';
 useEffect(()=>{
  let current=true;const timer=setTimeout(()=>{
   const get=(q:string)=>loadOptions?loadOptions(q):referenceLookup(api,resource!,q);
   const params=new URLSearchParams({q:query,page:String(page)});
   void get(params.toString()).then(async rows=>{
    const ids=selectedKey.split(',').filter(Boolean);const missing=ids.filter(key=>!rows.some(row=>row.id===key));
    const found=await Promise.all(missing.map(key=>get(new URLSearchParams({include:key}).toString())));
    if(!current)return;
    setMatches(previous=>page>1?[...new Map([...previous,...rows].map(row=>[row.id,row])).values()]:rows);
    setKnown(previous=>[...new Map([...previous,...rows,...found.flat()].map(row=>[row.id,row])).values()]);
    setMore(rows.length===50);setError(missing.some(key=>!found.flat().some(row=>row.id===key))?'The selected record is no longer available. Clear it and choose an existing record.':'');setLoaded(requestKey);
   }).catch((e:Error)=>{if(current){setError(e.message);setLoaded(requestKey);}});
  },200);
  return()=>{current=false;clearTimeout(timer);};
 },[resource,loadOptions,query,page,selectedKey,requestKey]);
 useEffect(()=>{input.current?.setCustomValidity(pending?`Select an existing ${label.toLowerCase()} from the results.`:error||'');},[pending,error,label]);
 function change(text:string){onChange(multiple?[...selected,...(text?[UNSELECTED_REFERENCE+text]:[])]:text?UNSELECTED_REFERENCE+text:null);setPage(1);setOpen(true);setActive(-1);}
 function choose(row:Lookup){if(loading||error||row.is_active===false||input.current?.matches(':disabled'))return;onChange(multiple?[...new Set([...selected,row.id])]:row.id);setPage(1);setOpen(false);setActive(-1);input.current?.focus();}
 function keyDown(e:KeyboardEvent<HTMLInputElement>){
  if(e.key==='Escape'&&open){e.preventDefault();e.stopPropagation();setOpen(false);return;}
  if(loading||error){if(['Enter','ArrowDown','ArrowUp'].includes(e.key))e.preventDefault();return;}
  if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)&&(open||e.key.startsWith('Arrow'))){e.preventDefault();setOpen(true);if(!visible.length)return;let next=e.key==='Home'?0:e.key==='End'?visible.length-1:(active+(e.key==='ArrowUp'?-1:1)+visible.length)%visible.length;for(let i=0;i<visible.length&&visible[next].is_active===false;i++)next=(next+1)%visible.length;setActive(next);document.getElementById(`${id}-option-${next}`)?.scrollIntoView({block:'nearest'});}
  if(e.key==='Enter'&&open&&active>=0&&visible[active]){e.preventDefault();choose(visible[active]);}
 }
 return <div className="ui-reference" ref={container} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node|null))setOpen(false);}}>
  <div className={`ui-reference-control ${message?'has-error':''}`}>
   {multiple&&selected.map(key=><span className="ui-reference-chip" key={key}>{known.find(row=>row.id===key)?showLabel(known.find(row=>row.id===key)!):'Loading selected record…'}{!disabled&&<button type="button" aria-label={`Remove ${known.find(row=>row.id===key)?.name||label}`} onClick={()=>onChange(raw.filter(v=>v!==key))}>×</button>}</span>)}
   <input id={inputId} ref={input} role="combobox" aria-label={label} aria-expanded={open&&!disabled} aria-controls={`${id}-results`} aria-autocomplete="list" aria-activedescendant={open&&active>=0?`${id}-option-${active}`:undefined} aria-invalid={!!message||!!pending&&!open} aria-describedby={message?`${id}-message`:undefined} aria-required={required} autoComplete="off" disabled={disabled} required={required&&!selected.length} placeholder={`Search ${label.toLowerCase()}…`} value={displayed} onFocus={()=>setOpen(true)} onChange={e=>change(e.target.value)} onKeyDown={keyDown} onInvalid={()=>setOpen(false)}/>
   {!disabled&&(selected.length>0||pending)&&<button type="button" className="ui-reference-clear" aria-label={`Clear ${label}`} onClick={()=>{onChange(multiple?[]:null);setPage(1);input.current?.focus();}}>×</button>}
  </div>
  {open&&!disabled&&<div className="ui-reference-results"><ul id={`${id}-results`} role="listbox" aria-label={`${label} results`} aria-multiselectable={multiple||undefined}>
   {!loading&&!error&&visible.map((row,index)=><li key={row.id} role="option" id={`${id}-option-${index}`} aria-selected={active===index} aria-disabled={row.is_active===false} data-record-id={row.id} onPointerDown={e=>e.preventDefault()} onClick={()=>choose(row)} className={active===index?'is-active':''}>{showLabel(row)}</li>)}
  </ul>{loading?<p role="status">Searching…</p>:!visible.length&&!error?<p role="status">{multiple&&selected.length&&!query?'All matching records are selected.':'No matching records.'}</p>:null}
   {!loading&&more&&<button type="button" className="button-text" onMouseDown={e=>e.preventDefault()} onClick={()=>setPage(page+1)}>Load more results</button>}
   {error&&<button type="button" className="button-text" onClick={()=>setRefresh(refresh+1)}>Retry search</button>}
  </div>}
  {message&&<small id={`${id}-message`} role="alert" className="ui-reference-error">{message}</small>}
 </div>;
}
