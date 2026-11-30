'use client';
import Link from 'next/link';
import {useCallback,useEffect,useState} from 'react';
import type {AuctionParticipant,Page} from '@nexahoreca/api-client';
import {formatPostalAddress} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {formatLocalTime} from '@/lib/format';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions,CheckboxField} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';
import {RecordDialog} from '@/components/ui/record-dialog';
import {StatusBadge} from '@/components/ui/display';

import {SupplierBiddingRoom} from './live';
import {AuctionNotices} from './auction-notices';

import type {Notice} from './auction-notices';
type Attachment={id:string;title:string;filename:string;current_revision:number};

export function SupplierAuctions(){
 const [rows,setRows]=useState<AuctionParticipant[]>([]),[notices,setNotices]=useState<Notice[]>([]),[detail,setDetail]=useState<AuctionParticipant|null>(null),[files,setFiles]=useState<Attachment[]>([]);
 const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false),[accepted,setAccepted]=useState(false),[question,setQuestion]=useState('');
 const load=useCallback(async()=>{try{const [r,n]=await Promise.all([api.request<AuctionParticipant[]>('/supplier/auctions'),api.request<Notice[]>('/supplier/auctions/notices')]);setRows(r);setNotices(n);}catch(e){setError(e);}},[]);
 useEffect(()=>{const timer=setTimeout(()=>void load(),0);return()=>clearTimeout(timer);},[load]);
 async function open(id:string){setBusy(true);setError(null);setFiles([]);setAccepted(false);setQuestion('');try{const row=await api.request<AuctionParticipant>('/supplier/auctions/'+id);setDetail(row);if(row.config){const docs=await api.request<Page<Attachment>>('/documents/records?'+new URLSearchParams({entity:'auction',entity_id:row.auction_id}));setFiles(docs.items);}}catch(e){setError(e);}finally{setBusy(false);}}
 async function act(action:string,body:object){if(!detail)return;setBusy(true);setError(null);try{await api.request('/supplier/auctions/'+detail.id+'/'+action,'POST',{command_id:crypto.randomUUID(),...body});await open(detail.id);await load();}catch(e){setError(e);}finally{setBusy(false);}}
 return <><div className="page-heading"><div><p className="eyebrow">SUPPLIER SELF-SERVICE</p><h1>My auction invitations</h1><p>Review specifications, technical status and fixed terms before confirming participation.</p></div><Link href="/supplier">Supplier portal</Link></div><ErrorMessage error={error}/><section className="panel"><TableHeader title="Invited auctions" actions={<Button variant="secondary" disabled={busy} onClick={()=>void load()}>Refresh invitations</Button>}/><DataTable label="Supplier auction invitations"><thead><tr><th>Auction</th><th>Revision</th><th>Opening</th><th>Technical</th><th>Participation</th><th>Actions</th></tr></thead><tbody>{[...rows].sort((a,b)=>Number(a.revision<a.current_revision)-Number(b.revision<b.current_revision)||b.revision-a.revision).map(r=>{const superseded=r.revision<r.current_revision;return <tr key={r.id} className={superseded?'is-superseded':''}><td>{r.code} · {r.title}</td><td>{r.revision}</td><td>{superseded?'—':formatLocalTime(r.opens_at)}</td><td>{r.qualification}</td><td>{superseded?`Superseded by revision ${r.current_revision}`:r.participation}</td><td><Button variant="text" disabled={busy} onClick={()=>void open(r.id)}>Review invitation</Button></td></tr>;})}</tbody></DataTable>{!rows.length&&<p>No auctions have been invited to your supplier login.</p>}</section>
 <AuctionNotices notices={notices}/>
 {detail&&<RecordDialog title={detail.code+' · Revision '+detail.revision} onClose={()=>setDetail(null)} busy={busy} feedback={<ErrorMessage error={error}/>}><div className="invite">
 <header className="invite-head"><div><p className="eyebrow">{detail.title}</p><div className="invite-chips"><StatusBadge status={detail.qualification}>Technical: {detail.qualification}</StatusBadge><StatusBadge status={detail.participation==='confirmed'?'confirmed':detail.participation}>Participation: {detail.participation}</StatusBadge><StatusBadge status={detail.terms_accepted?'accepted':'pending'}>Terms: {detail.terms_accepted?'Accepted':'Pending'}</StatusBadge></div></div>
  <ol className="invite-steps" aria-label="Participation progress">{[['Technically qualified',detail.qualification==='qualified'],['Terms accepted & participation confirmed',detail.terms_accepted&&detail.participation==='confirmed'],['Ready to bid',detail.ready_to_bid]].map(([label,done],index)=><li key={index} className={done?'is-done':''}><span>{index+1}</span>{label as string}</li>)}</ol></header>
 <p className={`invite-readiness ${detail.ready_to_bid?'is-ready':'is-blocked'}`}>{detail.ready_to_bid?'Qualification, terms and participation requirements are met.':detail.eligibility_reasons.join(' ')}</p>
 {detail.can_respond&&(detail.terms_accepted&&detail.participation==='confirmed'
  ?<section className="invite-confirmed" aria-label="Participation confirmed"><p><strong>You confirmed participation for revision {detail.revision}.</strong> Bidding opens at {formatLocalTime(detail.opens_at)}. You can still withdraw before it opens.</p><Button variant="secondary" size="sm" disabled={busy} onClick={()=>void act('respond',{version:detail.version,decision:'decline'})}>Withdraw participation</Button></section>
  :<section className="invite-confirm" aria-label="Confirm participation"><h3>Confirm your participation</h3><p>I accept the specifications, fixed commercial terms and auction rules for revision {detail.revision}.</p><CheckboxField label="Accept current auction terms" checked={accepted} onChange={e=>setAccepted(e.target.checked)}/><FormActions><Button variant="secondary" disabled={busy} onClick={()=>void act('respond',{version:detail.version,decision:'decline'})}>Decline participation</Button><Button disabled={busy||!accepted||detail.qualification!=='qualified'} onClick={()=>void act('respond',{version:detail.version,decision:'confirm',accept_terms:accepted,terms_digest:detail.terms_digest})}>Accept terms & confirm participation</Button></FormActions></section>)}
 <SupplierBiddingRoom participantId={detail.id} auctionCode={detail.code} ladder={!!(detail.config as unknown as {auto_sourcing?:{reduction_basis?:string}}|undefined)?.auto_sourcing?.reduction_basis}/>
 {detail.config&&<>
  <section className="invite-section"><h3>Specifications and lots</h3>{detail.config.description&&<p className="muted">{detail.config.description}</p>}
   <DataTable label="Invited auction products" pageSize={0}><thead><tr><th>Product</th><th>Quantity</th><th>UOM</th></tr></thead><tbody>{detail.config.lines.map(l=><tr key={l.id}><td>{l.product_code} · {l.product}</td><td>{l.quantity}</td><td>{l.uom}</td></tr>)}</tbody></DataTable>
   <div className="invite-lots">{detail.config.lots.map((l,i)=><article key={i}><h4>{l.name}</h4><p className="invite-lot-price">Starting lot price <strong>₹{Number(l.starting_price).toLocaleString('en-IN',{minimumFractionDigits:2})}</strong></p><p className="muted">{l.specifications}</p><small>{detail.config?.lines.filter(line=>l.source_line_ids.includes(line.id)).map(line=>line.product_code).join(', ')}</small></article>)}</div></section>
  <section className="invite-section"><h3>Delivery and fixed terms</h3><dl>
   <div><dt>Deliver to</dt><dd>{detail.config.warehouse}<small>{formatPostalAddress(detail.config.delivery_address)}</small></dd></div>
   <div><dt>Required by</dt><dd>{detail.config.required_on}</dd></div>
   <div><dt>Payment terms</dt><dd>{detail.config.payment_term}</dd></div>
   <div><dt>Opening</dt><dd>{formatLocalTime(detail.opens_at)}</dd></div>
   <div><dt>Closing</dt><dd>{formatLocalTime(detail.closes_at)}</dd></div>
   <div><dt>Minimum suppliers</dt><dd>{detail.config.minimum_suppliers}</dd></div>
   <div><dt>Minimum reduction</dt><dd>{detail.config.minimum_reduction} {detail.config.reduction_type==='percent'?'%':'INR'}</dd></div>
   <div><dt>Tie-break</dt><dd>First server-accepted bid</dd></div>
   <div><dt>Extensions</dt><dd>{detail.config.maximum_extensions} × {detail.config.extension_duration_seconds}s (window {detail.config.extension_window_seconds}s)</dd></div>
  </dl><p className="muted">{detail.config.commercial_terms} {detail.config.price_basis}</p>
  {detail.config.evaluation_policy&&<div className="room-rules"><strong>Published evaluation and award policy</strong><p>Full-basket delivered net ranking excluding GST. Item unit prices and included freight/charges must reconcile to every net lot total. GST on included charges: {detail.config.award_rules?.charges_tax_rate}%. Fixed delivery date and payment terms apply.</p><p>One eligible supplier receives the complete basket. The eligible leader is recommended; selection of another eligible supplier requires recorded justification and independent review. Rank is not an award; no split allocation is permitted.</p></div>}</section>
  <section className="invite-section"><h3>Shared attachments</h3>{files.length?<ul className="invite-files">{files.map(file=><li key={file.id}><a href={`/api/documents/records/${file.id}/versions/${file.current_revision}/download`}>{file.title} · {file.filename}</a></li>)}</ul>:<p className="muted">No attachments have been shared with participants.</p>}</section>
  <section className="invite-section"><h3>Common clarifications</h3>{detail.clarifications?.length?detail.clarifications.map(q=><article key={q.id} className="invite-qa"><p><strong>{q.own?'Your question':'Shared question'}:</strong> {q.question}</p><p>{q.answer||<span className="muted">Awaiting buyer response</span>}</p></article>):<p className="muted">No clarifications yet.</p>}
   {detail.can_respond&&<form onSubmit={e=>{e.preventDefault();void act('questions',{question});}}><FormField label="Pre-bid clarification question" required><textarea required minLength={5} maxLength={4000} value={question} onChange={e=>setQuestion(e.target.value)}/></FormField><p className="muted">The buyer may publish the question and answer to all eligible participants. Avoid confidential information.</p><Button type="submit" variant="secondary" disabled={busy}>Submit clarification question</Button></form>}</section>
 </>}
 <FormActions><Button variant="secondary" disabled={busy} onClick={()=>void open(detail.id)}>Refresh invitation</Button><Button variant="secondary" onClick={()=>setDetail(null)}>Close invitation</Button></FormActions></div></RecordDialog>}
 </>;
}
