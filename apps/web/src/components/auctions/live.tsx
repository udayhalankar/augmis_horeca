'use client';
import {useEffect,useState,useCallback} from 'react';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import type {AuctionLive,AuctionBidInput,AuctionBidAcknowledgement} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';

function useRoom(path:string){
 const [snapshot,setSnapshot]=useState<{room:AuctionLive;received:number}|null>(null),[error,setError]=useState<unknown>(null),[refresh,setRefresh]=useState(0),[mono,setMono]=useState(0);
 useEffect(()=>{
  let active=true,fetching=false;
  const disconnected=()=>setError(new Error('Connection offline. Reconnect and refresh the auction room.'));
  const pull=()=>{if(fetching)return;if(!navigator.onLine){disconnected();return;}fetching=true;void api.request<AuctionLive>(path).then(room=>{if(active){setSnapshot({room,received:performance.now()});setError(null);}}).catch(e=>{if(active)setError(e);}).finally(()=>{fetching=false;});};
  const initial=setTimeout(pull,0);const poll=setInterval(pull,1500);const timer=setInterval(()=>setMono(performance.now()),250);
  window.addEventListener('online',pull);window.addEventListener('focus',pull);window.addEventListener('offline',disconnected);
  return()=>{active=false;clearTimeout(initial);clearInterval(poll);clearInterval(timer);window.removeEventListener('online',pull);window.removeEventListener('focus',pull);window.removeEventListener('offline',disconnected);};
 },[path,refresh]);
 const reload=useCallback(()=>setRefresh(n=>n+1),[]);
 const elapsed=snapshot?Math.max(0,mono-snapshot.received):0;
 const room=snapshot?.room||null;
 // Countdown advances from a server timestamp using a monotonic timer. Device
 // wall-clock settings never determine bidding eligibility or closing.
 const serverNow=room?Date.parse(room.server_at)+elapsed:0;
 const target=room?Date.parse(room.phase==='waiting'?room.opens_at:room.closes_at):0;
 return {room,error,reload,stale:!snapshot||elapsed>5000||!!error,seconds:room?.phase==='paused'?Number(room.remaining_seconds):Math.max(0,Math.ceil((target-serverNow)/1000))};
}

const money=(v:string)=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(Number(v));
function time(value:string,zone:string){return new Date(value).toLocaleString('en-IN',{timeZone:zone});}
function Clock({room,seconds,stale}:{room:AuctionLive;seconds:number;stale:boolean}){
 const duration=`${Math.floor(seconds/3600)}h ${Math.floor(seconds%3600/60)}m ${Math.floor(seconds%60)}s`;
 return <section aria-label="Auction server status"><p><strong>Status: {room.phase.replaceAll('_',' ')}</strong>{room.outcome&&` · ${room.outcome.replaceAll('_',' ')}`}</p><p role="status">{stale?'Connection interrupted or ranking stale — refresh before bidding.':'Connected · rankings refresh every 1.5 seconds.'}</p><p><strong>{room.phase==='waiting'?'Opens in':room.phase==='paused'?'Time remaining (paused)':'Time remaining'}: {['closed','cancelled','blocked'].includes(room.phase)?'Bidding unavailable':duration}</strong></p><p>Effective closing: {time(room.closes_at,room.timezone)} ({room.timezone}) · Extensions: {room.extensions}/{room.maximum_extensions}</p><p className="muted">Server snapshot: {time(room.server_at,room.timezone)}. The server decides whether a bid arrived in time. Rank is provisional and is not an award.</p>{!room.rules_supported&&<p role="alert">This publication predates the live-bidding rules. The buyer must revise, save and obtain fresh independent approval before live bidding.</p>}</section>;
}

export function SupplierBiddingRoom({participantId}:{participantId:string}){
 const {user}=useSession();const {room,error,reload,stale,seconds}=useRoom('/supplier/auctions/'+participantId+'/room');
 const [prices,setPrices]=useState<Record<number,string>>({}),[pending,setPending]=useState<AuctionBidInput|null>(null),[ack,setAck]=useState<AuctionBidAcknowledgement|null>(null),[failure,setFailure]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const [unitPrices,setUnitPrices]=useState<Record<string,string>>({}),[charges,setCharges]=useState<Record<string,string>>({});
 const storageKey=user?'nexa-auction-pending:'+user.id+':'+participantId:null;
 useEffect(()=>{
  if(!storageKey)return;
  const timer=setTimeout(()=>{try{const raw=localStorage.getItem(storageKey);if(raw){const value=JSON.parse(raw) as AuctionBidInput;if(value.command_id&&Array.isArray(value.prices))setPending(value);}}catch{setFailure(new Error('The pending bid could not be recovered from this browser. Check your accepted history before submitting a new bid.'));}},0);
  return()=>clearTimeout(timer);
 },[storageKey]);
 async function transmit(body:AuctionBidInput){
  setBusy(true);setFailure(null);
  try{
   const result=await api.request<AuctionBidAcknowledgement>('/supplier/auctions/'+participantId+'/bids','POST',body);
   setAck(result);
   if(storageKey)localStorage.removeItem(storageKey);
   setPending(null);reload();
  }catch(e){setFailure(e);reload();}finally{setBusy(false);}
 }
 async function submit(e:React.FormEvent){
  e.preventDefault();if(!room||!storageKey||pending||stale||!navigator.onLine||!room.can_bid||seconds<=0)return;
  const body:AuctionBidInput={command_id:crypto.randomUUID(),revision:room.revision,sequence:room.sequence,prices:(room.lots||[]).map(lot=>({lot:lot.lot,amount:prices[lot.lot]||''})),...(room.evaluation_policy?{breakdown:(room.lots||[]).map(lot=>({lot:lot.lot,freight:charges[lot.lot+':freight']||'0',other_charges:charges[lot.lot+':other']||'0',items:(lot.lines||[]).map(line=>({source_line_id:line.id,unit_price:unitPrices[line.id]||''}))}))}:{})};
  try{localStorage.setItem(storageKey,JSON.stringify(body));setPending(body);await transmit(body);}catch{setFailure(new Error('This browser could not safely retain the submission ID. No new bid was submitted.'));}
 }
 return <section className="panel"><TableHeader title="Supplier bidding room" actions={<Button variant="secondary" onClick={reload}>Refresh bidding room</Button>}/><ErrorMessage error={error||failure}/>{room?<><Clock room={room} seconds={seconds} stale={stale}/><p>Visibility: your own bids and rank only. All lots are required. Every lot must reduce your own previous lot price, or its starting price for your first bid, by {room.minimum_reduction} {room.reduction_type==='percent'?'%':'INR'}. Amounts are net delivered lot totals excluding GST.</p>
 {room.own_bid?<><h3>Current own bid</h3><p><strong>{money(room.own_bid.total)} · Rank: {room.own_bid.rank??'Not currently eligible'}</strong>{stale&&' (stale snapshot)'}</p><p>Accepted: {time(room.own_bid.accepted_at,room.timezone)}</p><DataTable label="Current own lot prices"><thead><tr><th>Lot</th><th>Own price</th></tr></thead><tbody>{room.own_bid.prices.map(price=><tr key={price.lot}><td>{room.lots?.find(l=>l.lot===price.lot)?.name}</td><td>{money(price.amount)}</td></tr>)}</tbody></DataTable></>:<p>No accepted bid from your supplier yet.</p>}
 {ack&&<section role="status" aria-label="Bid acknowledgement"><h3>{ack.accepted?'Bid accepted':'Bid rejected'}</h3><p>{ack.message}</p><p>Server acknowledgement: {time(ack.server_at,room.timezone)} · {ack.code.replaceAll('_',' ')}</p>{ack.accepted_at&&<p>Accepted at: {time(ack.accepted_at,room.timezone)} · Rank at acknowledgement: {ack.bid?.rank??'—'}</p>}</section>}
 {pending&&<section role="alert"><h3>Submission awaiting acknowledgement</h3><p>A response may have been lost. Retry this exact submission to recover the server decision. Do not send a new bid or change its prices.</p><p>Submission: {pending.command_id}</p><Button disabled={busy} onClick={()=>void transmit(pending)}>Retry pending submission</Button></section>}
 <form onSubmit={submit}><fieldset disabled={busy||stale||!!pending||!room.can_bid||seconds<=0}><legend>Submit improved bid</legend>{room.lots?.map(lot=><fieldset key={lot.lot}><legend>{lot.name}</legend><p>Starting net price: {money(lot.starting_price)}</p><FormField label={lot.name+' · Net delivered lot total (INR)'} required><input inputMode="decimal" required pattern="[0-9]+([.][0-9]{1,2})?" value={prices[lot.lot]||''} onChange={e=>setPrices(value=>({...value,[lot.lot]:e.target.value}))}/></FormField>{room.evaluation_policy&&<><p>Item net values plus included charges must equal the net lot total. Delivery commitment: fixed published date; payment terms remain fixed. Included charges GST: {room.award_rules?.charges_tax_rate}%.</p>{lot.lines?.map(line=><FormField key={line.id} label={line.product_code+' · Unit price (INR) · '+line.quantity+' '+line.uom+' · GST '+line.tax_rate+'%'} required><input type="number" required min="0" step="0.000001" value={unitPrices[line.id]||''} onChange={e=>setUnitPrices(value=>({...value,[line.id]:e.target.value}))}/></FormField>)}<div className="form-grid"><FormField label={lot.name+' · Included freight (INR)'}><input type="number" min="0" step="0.01" value={charges[lot.lot+':freight']||'0'} onChange={e=>setCharges(value=>({...value,[lot.lot+':freight']:e.target.value}))}/></FormField><FormField label={lot.name+' · Included other charges (INR)'}><input type="number" min="0" step="0.01" value={charges[lot.lot+':other']||'0'} onChange={e=>setCharges(value=>({...value,[lot.lot+':other']:e.target.value}))}/></FormField></div></>}</fieldset>)}<p>No offline bids are queued or automatically submitted after reconnection.</p><Button type="submit">Submit bid</Button></fieldset></form>
 {!room.can_bid&&<p>{room.eligibility_reasons?.join(' ')||'Bidding is unavailable in the current auction state.'}</p>}
 <h3>Own accepted bid history</h3><DataTable label="Own accepted bids"><thead><tr><th>Server time</th><th>Bid sequence</th><th>Net total</th></tr></thead><tbody>{room.history.map(bid=><tr key={bid.id}><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.sequence}</td><td>{money(bid.total)}</td></tr>)}</tbody></DataTable></>:<p>Loading the authoritative auction state…</p>}</section>;
}

export function BuyerLiveConsole({auctionId}:{auctionId:string}){
 const {user}=useSession();const {room,error,reload,stale,seconds}=useRoom('/auctions/'+auctionId+'/live');
 const [action,setAction]=useState(''),[note,setNote]=useState(''),[failure,setFailure]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const canManage=!!user?.permissions.includes('auctions.manage');
 async function control(e:React.FormEvent){e.preventDefault();if(!room)return;setBusy(true);setFailure(null);try{await api.request('/auctions/'+auctionId+'/control','POST',{command_id:crypto.randomUUID(),revision:room.revision,sequence:room.sequence,action,note});setAction('');reload();}catch(e){setFailure(e);}finally{setBusy(false);}}
 return <section><TableHeader title="Buyer live console" actions={<Button variant="secondary" onClick={reload}>Refresh live console</Button>}/><ErrorMessage error={error}/>{room&&<><Clock room={room} seconds={seconds} stale={stale}/><p>Eligible distinct suppliers: {room.eligible_suppliers} / minimum {room.minimum_suppliers} · Eligible suppliers with bids: {room.bidding_suppliers}</p>
 {canManage&&<FormActions>{room.phase==='live'&&<Button disabled={stale} onClick={()=>{setAction('pause');setNote('');}}>Pause for technical interruption</Button>}{room.phase==='paused'&&<Button disabled={stale} onClick={()=>{setAction('resume');setNote('');}}>Resume bidding</Button>}{['waiting','live','paused','blocked'].includes(room.phase)&&<Button variant="secondary" disabled={stale} onClick={()=>{setAction('cancel');setNote('');}}>Cancel live round</Button>}</FormActions>}
 <h3>Supplier participation</h3><DataTable label="Live auction participation"><thead><tr><th>Supplier</th><th>Contact</th><th>Technical</th><th>Participation</th><th>Eligible</th></tr></thead><tbody>{room.participants?.map((p,i)=><tr key={i}><td>{p.supplier}</td><td>{p.contact}</td><td>{p.qualification}</td><td>{p.participation}</td><td>{p.eligible?'Yes':'No'}</td></tr>)}</tbody></DataTable>
 <h3>Current offers</h3><DataTable label="Buyer auction offers"><thead><tr><th>Supplier</th><th>Rank</th><th>Latest total</th><th>Accepted</th><th>Eligible</th></tr></thead><tbody>{room.offers?.map(bid=><tr key={bid.id}><td>{bid.supplier}</td><td>{bid.rank??'—'}</td><td>{money(bid.total)}</td><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.eligible?'Yes':'No'}</td></tr>)}</tbody></DataTable>
 <h3>Price movements and accepted bid history</h3><DataTable label="Auction price movements"><thead><tr><th>Server time</th><th>Supplier</th><th>Total</th><th>Reduction from starting basket</th></tr></thead><tbody>{room.history.map(bid=><tr key={bid.id}><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.supplier}</td><td>{money(bid.total)}</td><td>{money(room.price_movements?.find(m=>m.sequence===bid.sequence)?.reduction_from_start||'0')}</td></tr>)}</tbody></DataTable>
 <details><summary>Live control history</summary>{room.history_events?.map((event,index)=><p key={index}>{time(event.at,room.timezone)} · {event.action.replaceAll('_',' ')} · {event.note}</p>)}</details></>}
 {action&&<FormDialogFrame title={'Auction control: '+action} busy={busy} onClose={()=>setAction('')} feedback={<ErrorMessage error={failure}/>}><DialogForm onSubmit={control} footer={<><FormActions><Button type="submit" disabled={busy||stale}>Confirm {action}</Button><Button variant="secondary" onClick={()=>setAction('')}>Back</Button></FormActions></>}><p>{action==='resume'?'Resuming restores the frozen remaining duration; all eligible participants receive the new deadline.':action==='pause'?'Accepted bids remain immutable. The remaining duration freezes until an authorized resume.':'Cancellation ends bidding and retains all accepted bids. It cannot be undone.'}</p><FormField label="Operational reason" required><textarea required minLength={5} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></FormField></DialogForm></FormDialogFrame>}
 </section>;
}
