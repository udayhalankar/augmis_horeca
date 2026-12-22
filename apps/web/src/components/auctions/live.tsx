'use client';
import {useEffect,useState,useCallback} from 'react';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import type {AuctionLive,AuctionBidInput,AuctionBidAcknowledgement} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {formatLocalTime} from '@/lib/format';
import {useSession} from '@/components/session-provider';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';
import {MarketCard,RulesLocked,LiveQuestions,RoomCompliance,BuyerQuestions,lotTotal} from './room-extras';
import './room.css';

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
// Always the viewer's local time.
function time(value:string,_zone?:string){void _zone;return formatLocalTime(value);}
function Clock({room,seconds,stale}:{room:AuctionLive;seconds:number;stale:boolean}){
 const h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60),sec=Math.floor(seconds%60);
 const ended=['closed','cancelled','blocked'].includes(room.phase);
 const pad=(n:number)=>String(n).padStart(2,'0');
 return <section aria-label="Auction server status" className={`room-status phase-${room.phase}`}>
  <div className="room-status-main">
   <p className="room-phase"><strong>Status: {room.phase.replaceAll('_',' ')}</strong>{room.outcome&&<span> · {room.outcome.replaceAll('_',' ')}</span>}</p>
   <p role="status" className={`room-connection${stale?' is-stale':''}`}>{stale?'Connection interrupted or ranking stale — refresh before bidding.':'Connected · rankings refresh every 1.5 seconds.'}</p>
  </div>
  <div className="room-countdown" aria-label={room.phase==='waiting'?'Opens in':'Time remaining'}>
   <span>{room.phase==='waiting'?'Opens in':room.phase==='paused'?'Time remaining (paused)':'Time remaining'}</span>
   <strong>{ended?'Bidding unavailable':`${h?pad(h)+':':''}${pad(m)}:${pad(sec)}`}</strong>
  </div>
  <dl className="room-facts">
   <div><dt>Effective closing</dt><dd>{time(room.closes_at,room.timezone)}</dd></div>
   <div><dt>Extensions used</dt><dd>{room.extensions} of {room.maximum_extensions}</dd></div>
   <div><dt>Server snapshot</dt><dd>{time(room.server_at,room.timezone)}</dd></div>
  </dl>
  <p className="room-note">The server decides whether a bid arrived in time. Rank is provisional and is not an award.</p>
  {!room.rules_supported&&<p role="alert" className="form-error">This publication predates the live-bidding rules. The buyer must revise, save and obtain fresh independent approval before live bidding.</p>}
 </section>;
}

type Market={current_lowest:string|null;next_bid_at_most:string;floor:string;step:string};
/** Auto-sourced auctions publish the current lowest bid per item on the public board; bidders need it for the ladder rule. */
function useMarket(code:string,enabled:boolean){
 const [lots,setLots]=useState<Market[]|null>(null);
 useEffect(()=>{
  if(!enabled)return;
  let live=true,slug='';
  const pull=async()=>{try{
   if(!slug)slug=(await api.request<{slug:string}>('/auto-sourcing/board-link')).slug;
   const board=await api.request<{items:{code:string;lots:Market[]}[]}>('/public/auction-board/'+encodeURIComponent(slug));
   const listing=board.items.find(item=>item.code===code);if(live)setLots(listing?listing.lots:null);
  }catch{if(live)setLots(null);}};
  void pull();const timer=setInterval(()=>void pull(),3000);
  return()=>{live=false;clearInterval(timer);};
 },[code,enabled]);
 return lots;
}

export function SupplierBiddingRoom({participantId,auctionCode='',ladder=false}:{participantId:string;auctionCode?:string;ladder?:boolean}){
 const {user}=useSession();const {room,error,reload,stale,seconds}=useRoom('/supplier/auctions/'+participantId+'/room');
 const market=useMarket(auctionCode,ladder&&!!auctionCode);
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
  const body:AuctionBidInput={command_id:crypto.randomUUID(),revision:room.revision,sequence:room.sequence,prices:(room.lots||[]).map(lot=>({lot:lot.lot,amount:lotValue(lot)})),...(room.evaluation_policy?{breakdown:(room.lots||[]).map(lot=>({lot:lot.lot,freight:charges[lot.lot+':freight']||'0',other_charges:charges[lot.lot+':other']||'0',items:(lot.lines||[]).map(line=>({source_line_id:line.id,unit_price:unitPrices[line.id]||''}))}))}:{})};
  try{localStorage.setItem(storageKey,JSON.stringify(body));setPending(body);await transmit(body);}catch{setFailure(new Error('This browser could not safely retain the submission ID. No new bid was submitted.'));}
 }
 const disabled=busy||stale||!!pending||!room?.can_bid||seconds<=0;
 const itemised=!!room?.evaluation_policy;
 // Quick bid per item: the lot total is worked out from item prices and charges, exactly as the server checks it.
 const lotValue=(lot:NonNullable<AuctionLive['lots']>[number])=>itemised?(lotTotal(lot.lines||[],unitPrices,charges[lot.lot+':freight']||'0',charges[lot.lot+':other']||'0')||''):(prices[lot.lot]||'');
 function fromLastBid(){
  const own=room?.own_bid;if(!own)return;
  setPrices(Object.fromEntries(own.prices.map(p=>[p.lot,p.amount])));
  const lots=(own.breakdown as {lots?:{lot:number;freight:string;other_charges:string;lines:{id:string;unit_price:string}[]}[]}|null)?.lots||[];
  setUnitPrices(Object.fromEntries(lots.flatMap(l=>l.lines.map(x=>[x.id,x.unit_price]))));
  setCharges(Object.fromEntries(lots.flatMap(l=>[[l.lot+':freight',l.freight],[l.lot+':other',l.other_charges]])));
 }
 /** One-click fill of the suggested total: scale the last bid (or starting prices) down, never above each lot's maximum. */
 function applyTarget(total:string){
  if(!room?.market)return;
  const target=Number(total),lots=room.lots||[],own=room.own_bid;
  if(itemised){
   const breakdown=(own?.breakdown as {lots?:{lot:number;freight:string;other_charges:string;lines:{id:string;unit_price:string}[]}[]}|null)?.lots;
   const units:Record<string,string>={...unitPrices},extra:Record<string,string>={...charges};
   if(breakdown){for(const l of breakdown){l.lines.forEach(x=>{units[x.id]=x.unit_price;});extra[l.lot+':freight']=l.freight;extra[l.lot+':other']=l.other_charges;}}
   const lines=lots.flatMap(l=>l.lines||[]);
   if(lines.some(line=>!units[line.id])){setFailure(new Error('Enter your item prices first; the suggested total is then spread over them.'));return;}
   const fixed=lots.reduce((sum,l)=>sum+Number(extra[l.lot+':freight']||0)+Number(extra[l.lot+':other']||0),0);
   const items=lines.reduce((sum,line)=>sum+Number(line.quantity)*Number(units[line.id]),0);
   const factor=items>0?Math.min(1,(target-fixed)/items):1;
   if(factor<=0){setFailure(new Error('The suggested total does not cover your freight and other charges. Lower them or enter prices yourself.'));return;}
   setUnitPrices(Object.fromEntries(lines.map(line=>[line.id,(Math.floor(Number(units[line.id])*factor*1e6)/1e6).toFixed(6).replace(/\.?0+$/,'')])));setCharges(extra);
  }else{
   const base=lots.map(l=>Number(own?.prices.find(p=>p.lot===l.lot)?.amount??l.starting_price));
   const whole=base.reduce((a,b)=>a+b,0),cap=room.market.lot_max;
   setPrices(Object.fromEntries(lots.map((l,i)=>[l.lot,Math.min(Number(cap.find(c=>c.lot===l.lot)?.amount??base[i]),Math.floor(base[i]*target/whole*100)/100).toFixed(2)])));
  }
  setFailure(null);
 }
 return <section className="panel room"><TableHeader title="Supplier bidding room" actions={<Button variant="secondary" onClick={reload}>Refresh bidding room</Button>}/><ErrorMessage error={error||failure}/>{room?<><Clock room={room} seconds={seconds} stale={stale}/>
 <div className="room-rules">{ladder?<><strong>Bidding rule</strong><p>Each lot bid must be at least one step below the <b>current lowest bid of any supplier</b> (your first bid: below the starting price), and not below the floor. Amounts are net delivered lot totals excluding GST.</p></>:<><strong>Bidding rule</strong><p>Visibility: {room.visibility==='best_price_and_rank'?'the current lowest bid (never who placed it) and your own rank':'your own bids and rank only'}. All lots are required. Every lot must reduce your own previous lot price, or its starting price for your first bid, by {room.minimum_reduction} {room.reduction_type==='percent'?'%':'INR'}. Amounts are net delivered lot totals excluding GST.</p></>}</div>
 {room.market&&!ladder&&<MarketCard market={room.market} disabled={disabled} onUse={applyTarget}/>}
 {room.rules&&<RulesLocked rules={room.rules}/>}
 {ack&&<section role="status" aria-label="Bid acknowledgement" className={`room-ack ${ack.accepted?'is-accepted':'is-rejected'}`}><h3>{ack.accepted?'Bid accepted':'Bid rejected'}</h3><p>{ack.message}</p><p className="muted">Server acknowledgement: {time(ack.server_at,room.timezone)} · {ack.code.replaceAll('_',' ')}{ack.accepted_at&&<> · Accepted at: {time(ack.accepted_at,room.timezone)} · Rank at acknowledgement: {ack.bid?.rank??'—'}</>}</p></section>}
 {pending&&<section role="alert" className="room-ack is-rejected"><h3>Submission awaiting acknowledgement</h3><p>A response may have been lost. Retry this exact submission to recover the server decision. Do not send a new bid or change its prices.</p><p className="muted">Submission: {pending.command_id}</p><Button disabled={busy} onClick={()=>void transmit(pending)}>Retry pending submission</Button></section>}
 <div className="room-grid">
 <form onSubmit={submit} className="room-bid"><fieldset disabled={disabled}><legend>Submit improved bid</legend>
  {room.own_bid&&<p><Button variant="secondary" onClick={fromLastBid}>Start from my last bid</Button></p>}
  {room.lots?.map((lot,index)=>{const info=market?.[index];return <div key={lot.lot} className="room-lot"><div className="room-lot-head"><strong>{lot.name}</strong><span>Starting net price: {money(lot.starting_price)}</span></div>
   {ladder&&info&&<dl className="room-market"><div><dt>Current lowest</dt><dd className="is-lowest">{info.current_lowest?money(info.current_lowest):'No bids yet'}</dd></div><div><dt>Next bid at most</dt><dd>{money(info.next_bid_at_most)}</dd></div><div><dt>Step</dt><dd>{money(info.step)}</dd></div><div><dt>Floor</dt><dd>{money(info.floor)}</dd></div></dl>}
   <FormField label={lot.name+' · Net delivered lot total (INR)'} required><input inputMode="decimal" required pattern="[0-9]+([.][0-9]{1,2})?" readOnly={itemised} placeholder={itemised?'Worked out from your item prices':ladder&&info?`e.g. ${info.next_bid_at_most}`:'0.00'} value={lotValue(lot)} onChange={e=>setPrices(value=>({...value,[lot.lot]:e.target.value}))}/></FormField>
   {room.evaluation_policy&&<><p className="muted">Item net values plus included charges must equal the net lot total. Delivery commitment: fixed published date; payment terms remain fixed. Included charges GST: {room.award_rules?.charges_tax_rate}%.</p>{lot.lines?.map(line=><FormField key={line.id} label={line.product_code+' · Unit price (INR) · '+line.quantity+' '+line.uom+' · GST '+line.tax_rate+'%'} required><input type="number" required min="0" step="0.000001" value={unitPrices[line.id]||''} onChange={e=>setUnitPrices(value=>({...value,[line.id]:e.target.value}))}/></FormField>)}<div className="form-grid"><FormField label={lot.name+' · Included freight (INR)'}><input type="number" min="0" step="0.01" value={charges[lot.lot+':freight']||'0'} onChange={e=>setCharges(value=>({...value,[lot.lot+':freight']:e.target.value}))}/></FormField><FormField label={lot.name+' · Included other charges (INR)'}><input type="number" min="0" step="0.01" value={charges[lot.lot+':other']||'0'} onChange={e=>setCharges(value=>({...value,[lot.lot+':other']:e.target.value}))}/></FormField></div></>}
  </div>;})}
  <div className="room-submit"><p className="muted">No offline bids are queued or automatically submitted after reconnection.</p><Button type="submit">Submit bid</Button></div>
  {itemised&&<p className="muted">Quick entry: type unit prices; each lot total is worked out for you to the paisa.</p>}
  {!room.can_bid&&<p className="room-blocked">{room.eligibility_reasons?.join(' ')||'Bidding is unavailable in the current auction state.'}</p>}
 </fieldset></form>
 <aside className="room-position"><h3>Your position</h3>{room.own_bid?<><p className="room-own-total"><strong>{money(room.own_bid.total)} · Rank: {room.own_bid.rank??'Not currently eligible'}</strong>{stale&&' (stale snapshot)'}</p><p className="muted">Accepted: {time(room.own_bid.accepted_at,room.timezone)}</p><DataTable label="Current own lot prices" pageSize={0}><thead><tr><th>Lot</th><th>Own price</th></tr></thead><tbody>{room.own_bid.prices.map(price=><tr key={price.lot}><td>{room.lots?.find(l=>l.lot===price.lot)?.name}</td><td>{money(price.amount)}</td></tr>)}</tbody></DataTable></>:<p className="muted">No accepted bid from your supplier yet.</p>}
  <h3>Own accepted bid history</h3><DataTable label="Own accepted bids"><thead><tr><th>Server time</th><th>Bid sequence</th><th>Net total</th></tr></thead><tbody>{room.history.map(bid=><tr key={bid.id}><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.sequence}</td><td>{money(bid.total)}</td></tr>)}</tbody></DataTable>{!room.history.length&&<p className="muted">No bids yet.</p>}</aside>
 </div>
 <div className="room-grid"><LiveQuestions room={room}/><RoomCompliance auctionId={room.auction_id}/></div></>:<p className="muted">Loading the authoritative auction state…</p>}</section>;
}

export function BuyerLiveConsole({auctionId}:{auctionId:string}){
 const {user}=useSession();const {room,error,reload,stale,seconds}=useRoom('/auctions/'+auctionId+'/live');
 const [action,setAction]=useState(''),[note,setNote]=useState(''),[failure,setFailure]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const canManage=!!user?.permissions.includes('auctions.manage');
 async function control(e:React.FormEvent){e.preventDefault();if(!room)return;setBusy(true);setFailure(null);try{await api.request('/auctions/'+auctionId+'/control','POST',{command_id:crypto.randomUUID(),revision:room.revision,sequence:room.sequence,action,note});setAction('');reload();}catch(e){setFailure(e);}finally{setBusy(false);}}
 return <section><TableHeader title="Buyer live console" actions={<Button variant="secondary" onClick={reload}>Refresh live console</Button>}/><ErrorMessage error={error}/>{room&&<><Clock room={room} seconds={seconds} stale={stale}/><p>Eligible distinct suppliers: {room.eligible_suppliers} / minimum {room.minimum_suppliers} · Eligible suppliers with bids: {room.bidding_suppliers} · Bidders see: {room.visibility==='best_price_and_rank'?'lowest bid and own rank':'own rank only'} · Buyer extensions: {room.buyer_extensions??0} of {room.maximum_buyer_extensions??10}</p>
 {canManage&&<FormActions>{room.phase==='live'&&<Button disabled={stale} onClick={()=>{setAction('pause');setNote('');}}>Pause for technical interruption</Button>}{room.phase==='live'&&<Button disabled={stale||(room.buyer_extensions??0)>=(room.maximum_buyer_extensions??10)} onClick={()=>{setAction('extend');setNote('');}}>Extend +2 min</Button>}{['live','paused'].includes(room.phase)&&<Button variant="secondary" disabled={stale} onClick={()=>{setAction('close');setNote('');}}>Close early</Button>}{room.phase==='paused'&&<Button disabled={stale} onClick={()=>{setAction('resume');setNote('');}}>Resume bidding</Button>}{['waiting','live','paused','blocked'].includes(room.phase)&&<Button variant="secondary" disabled={stale} onClick={()=>{setAction('cancel');setNote('');}}>Cancel live round</Button>}</FormActions>}
 <h3>Supplier participation</h3><DataTable label="Live auction participation"><thead><tr><th>Supplier</th><th>Contact</th><th>Technical</th><th>Participation</th><th>Eligible</th></tr></thead><tbody>{room.participants?.map((p,i)=><tr key={i}><td>{p.supplier}</td><td>{p.contact}</td><td>{p.qualification}</td><td>{p.participation}</td><td>{p.eligible?'Yes':'No'}</td></tr>)}</tbody></DataTable>
 <h3>Current offers</h3><DataTable label="Buyer auction offers"><thead><tr><th>Supplier</th><th>Rank</th><th>Latest total</th><th>Accepted</th><th>Eligible</th></tr></thead><tbody>{room.offers?.map(bid=><tr key={bid.id}><td>{bid.supplier}</td><td>{bid.rank??'—'}</td><td>{money(bid.total)}</td><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.eligible?'Yes':'No'}</td></tr>)}</tbody></DataTable>
 <h3>Price movements and accepted bid history</h3><DataTable label="Auction price movements"><thead><tr><th>Server time</th><th>Supplier</th><th>Total</th><th>Reduction from starting basket</th></tr></thead><tbody>{room.history.map(bid=><tr key={bid.id}><td>{time(bid.accepted_at,room.timezone)}</td><td>{bid.supplier}</td><td>{money(bid.total)}</td><td>{money(room.price_movements?.find(m=>m.sequence===bid.sequence)?.reduction_from_start||'0')}</td></tr>)}</tbody></DataTable>
 <BuyerQuestions auctionId={auctionId}/>{room.rules&&<RulesLocked rules={room.rules}/>}
 <details><summary>Live control history</summary>{room.history_events?.map((event,index)=><p key={index}>{time(event.at,room.timezone)} · {event.action.replaceAll('_',' ')} · {event.note}</p>)}</details></>}
 {action&&<FormDialogFrame title={'Auction control: '+action} busy={busy} onClose={()=>setAction('')} feedback={<ErrorMessage error={failure}/>}><DialogForm onSubmit={control} footer={<><FormActions><Button type="submit" disabled={busy||stale}>{action==='extend'?'Extend by 2 minutes':action==='close'?'Close bidding now':'Confirm '+action}</Button><Button variant="secondary" onClick={()=>setAction('')}>Back</Button></FormActions></>}><p>{action==='extend'?'Adds 2 minutes to the closing time. The reason is logged and every bidder is told.':action==='close'?'Ends bidding now. With enough bidders the offers go to evaluation for award; otherwise the round closes without an award. The reason is logged and bidders are told.':action==='resume'?'Resuming restores the frozen remaining duration; all eligible participants receive the new deadline.':action==='pause'?'Accepted bids remain immutable. The remaining duration freezes until an authorized resume.':'Cancellation ends bidding and retains all accepted bids. It cannot be undone.'}</p><FormField label="Operational reason" required><textarea required minLength={5} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></FormField></DialogForm></FormDialogFrame>}
 </section>;
}
