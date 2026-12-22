'use client';
import {useCallback,useEffect,useState} from 'react';
import type {AuctionLive,AuctionMarket,AuctionRulesLocked} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {formatLocalTime} from '@/lib/format';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';

const money=(v:string|number)=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:2}).format(Number(v));
const DOC:Record<string,string>={po:'Purchase order',contract:'Supply contract',framework:'Framework agreement'};

/** Exact decimal helpers for the quick item entry: the server reconciles item values to the paisa. */
function scaled(value:string,places:number):bigint|null{
 const text=(value||'').trim();if(!/^\d+(\.\d+)?$/.test(text))return null;
 const [whole,fraction='']=text.split('.');if(fraction.length>places)return null;
 return BigInt(whole+fraction.padEnd(places,'0'));
}
function fromPaise(p:bigint){const s=p.toString().padStart(3,'0');return s.slice(0,-2)+'.'+s.slice(-2);}
/** Item net value, rounded half up to paise, as the server does: quantity × unit price. */
export function lineValue(quantity:string,unit:string):bigint|null{
 const q=scaled(quantity,6),u=scaled(unit,6);if(q===null||u===null)return null;
 const raw=q*u;const unitScale=BigInt(10)**BigInt(10);return (raw+unitScale/BigInt(2))/unitScale;
}
export function lotTotal(lines:{id:string;quantity:string}[],units:Record<string,string>,freight:string,other:string):string|null{
 let sum=BigInt(0);for(const line of lines){const v=lineValue(line.quantity,units[line.id]||'');if(v===null)return null;sum+=v;}
 const f=scaled(freight||'0',2),o=scaled(other||'0',2);if(f===null||o===null)return null;
 return fromPaise(sum+f+o);
}

/** "Lowest bid now ₹98,400 · your rank 3" and the suggested next bid with one-click fill. */
export function MarketCard({market,onUse,disabled}:{market:AuctionMarket;onUse:(total:string)=>void;disabled:boolean}){
 return <section className="room-market-card" aria-label="Live position">
  <p className="room-market-line"><strong>{market.best_total?`Lowest bid now ${money(market.best_total)}`:'No bids yet'} · your rank {market.rank??'—'}</strong></p>
  {market.suggestion&&<p>{market.suggestion}{market.suggested_total&&<> <Button variant="secondary" disabled={disabled} onClick={()=>onUse(market.suggested_total!)}>Use {money(market.suggested_total)}</Button></>}</p>}
  <p className="muted">You never see who placed the lowest bid. Each lot must still beat your own previous price by the minimum step.</p>
 </section>;
}

export function RulesLocked({rules}:{rules:AuctionRulesLocked}){
 return <details className="room-rules-locked"><summary>Rules locked for revision {rules.revision} · fingerprint {rules.terms_digest.slice(0,12)}…</summary>
  <dl className="room-facts">
   <div><dt>Bidders see</dt><dd>{rules.visibility==='best_price_and_rank'?'Lowest bid and own rank':'Own rank only'}</dd></div>
   <div><dt>Minimum step</dt><dd>{rules.minimum_reduction} {rules.reduction_type==='percent'?'%':'INR per lot'}</dd></div>
   <div><dt>Extensions</dt><dd>A bid in the last {rules.extension_window_seconds}s adds {rules.extension_duration_seconds}s, up to {rules.maximum_extensions} times</dd></div>
   <div><dt>Ties</dt><dd>The first bid the server accepted ranks higher</dd></div>
   <div><dt>Payment</dt><dd>{rules.payment_term} ({rules.payment_term_days} days)</dd></div>
   <div><dt>Delivery</dt><dd>By {rules.required_on} · {rules.delivery_terms}</dd></div>
   <div><dt>Document</dt><dd>{DOC[rules.contract_type||'contract']} · effective {rules.effective_on||'on signature'}</dd></div>
   {rules.bidnet&&<div><dt>Bid validity</dt><dd>{rules.bidnet.bid_validity_days} days after bidding closes</dd></div>}
   {rules.bidnet&&<div><dt>Signing</dt><dd>The winner signs the contract or PO within {rules.bidnet.respond_days} day(s) of receiving it</dd></div>}
   {rules.bidnet?.deposit&&<div><dt>Bid deposit</dt><dd>₹{rules.bidnet.deposit.amount} · {rules.bidnet.deposit.required?'required before bidding':'optional'}</dd></div>}
  </dl>
  {rules.bid_commitment&&<p className="room-commitment"><strong>Binding bid.</strong> {rules.bid_commitment}</p>}
  {rules.warranty&&<p>Warranty: {rules.warranty}</p>}{rules.scope&&<p>Scope: {rules.scope}</p>}
  {rules.conditions&&<p style={{whiteSpace:'pre-wrap'}}>Terms and conditions: {rules.conditions}</p>}
  <p className="muted">{rules.commercial_terms} These terms pass unchanged into the contract and purchase order. Bid prices are never changed after award.</p>
 </details>;
}

type Message={id:string;side:string;from:string;at:string;body:string};
type Thread={id:string;code:string;kind:string;subject:string;status:string;waiting_on:string;auction_id:string|null;own?:boolean;messages:Message[]};

function useThreads(path:string,auctionId:string){
 const [items,setItems]=useState<Thread[]>([]),[error,setError]=useState<unknown>(null),[tick,setTick]=useState(0);
 useEffect(()=>{let live=true;const pull=()=>void api.request<{items:Thread[]}>(path).then(r=>{if(live){setItems(r.items.filter(x=>x.auction_id===auctionId&&x.kind!=='dispute'));setError(null);}}).catch(e=>{if(live)setError(e);});
  pull();const timer=setInterval(pull,10000);return()=>{live=false;clearInterval(timer);};},[path,auctionId,tick]);
 return {items,error,reload:useCallback(()=>setTick(n=>n+1),[])};
}

/** Supplier: questions to the buyer during bidding. Answers to other bidders' questions appear without their names. */
export function LiveQuestions({room}:{room:AuctionLive}){
 const {items,error,reload}=useThreads('/supplier/bidnet/cases',room.auction_id);
 const [subject,setSubject]=useState(''),[body,setBody]=useState(''),[busy,setBusy]=useState(false),[failure,setFailure]=useState<unknown>(null);
 async function ask(e:React.FormEvent){e.preventDefault();setBusy(true);setFailure(null);
  try{await api.request('/supplier/bidnet/cases','POST',{kind:'clarification',subject,body,auction_id:room.auction_id});setSubject('');setBody('');reload();}catch(x){setFailure(x);}finally{setBusy(false);}}
 return <section className="room-qa"><h3>Questions and answers</h3><ErrorMessage error={error||failure}/>
  {items.length?items.map(t=><details key={t.id} open={t.status==='open'}><summary>{t.code} · {t.subject} · {t.waiting_on==='buyer'?'waiting for the buyer':'answered'}</summary>
   {t.messages.map(m=><p key={m.id}><strong>{m.from}</strong> · {formatLocalTime(m.at)}: {m.body}</p>)}</details>):<p className="muted">No questions yet. Questions and the buyer&apos;s answers are shared with all bidders, without names.</p>}
  <form onSubmit={ask}><FormField label="Subject" required><input required minLength={3} maxLength={200} value={subject} onChange={e=>setSubject(e.target.value)}/></FormField>
   <FormField label="Your question" required><textarea required minLength={3} maxLength={8000} value={body} onChange={e=>setBody(e.target.value)}/></FormField>
   <FormActions><Button type="submit" disabled={busy}>Ask the buyer</Button></FormActions></form>
 </section>;
}

/** Buyer: open questions from bidders for this auction, answered on the BIDNET clarifications page. */
export function BuyerQuestions({auctionId}:{auctionId:string}){
 const {items,error}=useThreads('/bidnet/cases',auctionId);
 const open=items.filter(t=>t.status==='open');
 return <section><h3>Live questions ({open.filter(t=>t.waiting_on==='buyer').length} waiting for you)</h3><ErrorMessage error={error}/>
  {open.length?<ul>{open.map(t=><li key={t.id}>{t.code} · {t.subject} · {t.waiting_on==='buyer'?'waiting for you':'answered'} · {t.messages.at(-1)?.body.slice(0,120)}</li>)}</ul>:<p className="muted">No open questions.</p>}
  <p><a href="/bidnet/disputes">Answer in BIDNET clarifications</a>. An answer is shared with every bidder, without the asker&apos;s name.</p>
 </section>;
}

type Doc={id:string;kind:string;label:string;title:string;filename:string;expires_on:string|null;status:string;review_note:string;uploaded_at:string};

/** Supplier: upload compliance documents from the bidding room. The buyer verifies them before they count. */
export function RoomCompliance({auctionId}:{auctionId:string}){
 const [data,setData]=useState<{items:Doc[];kinds:Record<string,string>;required:string[]}|null>(null),[error,setError]=useState<unknown>(null),[tick,setTick]=useState(0);
 const [kind,setKind]=useState('gst'),[title,setTitle]=useState(''),[expires,setExpires]=useState(''),[file,setFile]=useState<File|null>(null),[busy,setBusy]=useState(false);
 useEffect(()=>{let live=true;void api.request<{items:Doc[];kinds:Record<string,string>;required:string[]}>('/supplier/bidnet/compliance').then(r=>{if(live)setData(r);}).catch(e=>{if(live)setError(e);});return()=>{live=false;};},[tick]);
 async function upload(e:React.FormEvent){e.preventDefault();if(!file)return;setBusy(true);setError(null);
  const body=new FormData();body.set('kind',kind);body.set('title',title);body.set('expires_on',expires);body.set('auction_id',auctionId);body.set('file',file);
  try{await api.request('/supplier/bidnet/compliance','POST',body);setFile(null);setTitle('');setExpires('');setTick(n=>n+1);}catch(x){setError(x);}finally{setBusy(false);}}
 if(!data)return <ErrorMessage error={error}/>;
 return <section className="room-compliance"><h3>Compliance documents</h3><ErrorMessage error={error}/>
  {data.required.length>0&&<p>The buyer requires: {data.required.map(k=>data.kinds[k]).join(', ')}.</p>}
  {data.items.length?<ul>{data.items.map(d=><li key={d.id}>{d.label}: {d.title} · {d.filename} · <strong>{d.status}</strong>{d.expires_on&&<> · valid to {d.expires_on}</>}{d.review_note&&<> · “{d.review_note}”</>} · <a href={`/api/supplier/bidnet/compliance/${d.id}/file`}>Download</a></li>)}</ul>:<p className="muted">Nothing uploaded in BIDNET yet.</p>}
  <form onSubmit={upload}><div className="form-grid">
   <FormField label="Document" required><select value={kind} onChange={e=>setKind(e.target.value)}>{Object.entries(data.kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></FormField>
   <FormField label={kind==='certificate'?'Certificate name (for example FSSAI licence)':'Title'}><input required={kind==='certificate'} maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/></FormField>
   <FormField label="Valid to"><input type="date" value={expires} onChange={e=>setExpires(e.target.value)}/></FormField>
   <FormField label="File (PDF or image)" required><input type="file" required accept=".pdf,.png,.jpg,.jpeg" onChange={e=>setFile(e.target.files?.[0]||null)}/></FormField>
  </div><FormActions><Button type="submit" disabled={busy||!file}>Upload for verification</Button></FormActions></form>
 </section>;
}
