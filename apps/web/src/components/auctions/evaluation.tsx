'use client';
import Link from 'next/link';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {useEffect,useState} from 'react';
import type {Auction,AuctionEvaluation,AuctionOffer} from '@nexahoreca/api-client';
import {api} from '@/lib/api';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';

const money=(value:string)=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(Number(value));
function unitMoney(value:string){const [whole,fraction='']=value.split('.');return '₹'+new Intl.NumberFormat('en-IN').format(BigInt(whole))+'.'+fraction.replace(/0+$/,'').padEnd(2,'0');}
function OfferDetails({offer}:{offer:AuctionOffer}){
 const value=offer.commercial;
 if(!value?.lots)return <p>Accepted commercial breakdown is unavailable.</p>;
 return <section><h4>{offer.supplier} · {offer.rank?`Eligible rank ${offer.rank}`:'Ineligible'}</h4><p>Delivered net: {money(offer.net_total)} · GST: {money(String(Number(value.tax_amount)+Number(value.charges_tax)))} · Gross: {money(value.gross_total)} · Delivery: {value.delivery_on}</p>
 {value.lots.map(lot=><section key={lot.lot}><h4>{lot.name} · {money(lot.delivered_net)}</h4><p>Included freight: {money(lot.freight)} · Other charges: {money(lot.other_charges)}</p><DataTable label={offer.supplier+' '+lot.name+' item prices'}><thead><tr><th>Product</th><th>Quantity / UOM</th><th>Unit price</th><th>Net</th><th>GST rate</th><th>GST</th></tr></thead><tbody>{lot.lines.map(line=><tr key={line.id}><td>{line.product_code} · {line.product}</td><td>{line.quantity} {line.uom}</td><td>{unitMoney(line.unit_price)}</td><td>{money(line.net_amount)}</td><td>{line.tax_rate}%</td><td>{money(line.tax_amount)}</td></tr>)}</tbody></DataTable></section>)}
 </section>;
}

export function AuctionEvaluationPanel({auction,onChanged}:{auction:Auction;onChanged:()=>void}){
 const [result,setResult]=useState<AuctionEvaluation|null>(null),[error,setError]=useState<unknown>(null),[refresh,setRefresh]=useState(0),[selected,setSelected]=useState<AuctionOffer|null>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 useEffect(()=>{let current=true;void api.request<AuctionEvaluation>('/auctions/'+auction.id+'/evaluation').then(value=>{if(current){setResult(value);setError(null);}}).catch(e=>{if(current)setError(e);});return()=>{current=false;};},[auction.id,auction.version,refresh]);
 async function submit(e:React.FormEvent){e.preventDefault();if(!selected)return;setBusy(true);setError(null);try{
  await api.request('/auctions/'+auction.id+'/awards','POST',{command_id:crypto.randomUUID(),version:auction.version,bid_id:selected.bid_id,justification:reason});
  setSelected(null);setReason('');setNotice('Award submitted to the common approval inbox. No PO is created until final independent approval.');setRefresh(n=>n+1);onChanged();
 }catch(e){setError(e);}finally{setBusy(false);}}
 return <section className="panel"><TableHeader title="Evaluation and award" actions={<Button variant="secondary" onClick={()=>{setRefresh(n=>n+1);onChanged();}}>Refresh evaluation</Button>}/><ErrorMessage error={error}/>{notice&&<p role="status">{notice}</p>}{result&&<>
 <p>{result.basis}</p>{result.issue&&<p role="status">{result.issue}</p>}
 {!!result.offers.length&&<><p>The eligible leading basket is recommended. Rankings exclude GST under the published terms; GST and gross PO values are shown separately.</p><DataTable label="Final auction comparison"><thead><tr><th>Supplier</th><th>Eligible rank</th><th>Delivered net</th><th>GST</th><th>Gross</th><th>Delivery</th><th>Action</th></tr></thead><tbody>{result.offers.map(offer=><tr key={offer.bid_id}><td>{offer.supplier}{offer.rank===1&&' · Recommended'}</td><td>{offer.rank??'Ineligible'}</td><td>{money(offer.net_total)}</td><td>{offer.commercial?.gross_total?money(String(Number(offer.commercial.tax_amount)+Number(offer.commercial.charges_tax))):'—'}</td><td>{offer.commercial?.gross_total?money(offer.commercial.gross_total):'—'}</td><td>{offer.commercial?.delivery_on||'—'}</td><td>{result.can_recommend&&offer.eligible&&<Button onClick={()=>{setSelected(offer);setReason('');}}>Recommend {offer.supplier}</Button>}</td></tr>)}</tbody></DataTable>
 {result.offers.map(offer=><details key={offer.bid_id}><summary>{offer.supplier} · Item prices and included charges</summary><OfferDetails offer={offer}/></details>)}</>}
 <h4>Award history and purchase orders</h4><DataTable label="Auction awards"><thead><tr><th>Submitted by</th><th>Status</th><th>Justification</th><th>Standard PO</th></tr></thead><tbody>{result.awards.map(award=><tr key={award.id}><td>{award.created_by}</td><td>{award.status.replaceAll('_',' ')}</td><td>{award.justification}</td><td>{award.purchase_order_id?<Link href="/procurement">{award.purchase_order_code} · Open procurement</Link>:award.status==='pending_approval'?<Link href="/approvals">Common approval inbox</Link>:'No PO created'}</td></tr>)}</tbody></DataTable><p>Approved awards create a standard draft PO without re-entry. Existing PO approval, acknowledgement, ASN, GRN, invoice matching and payment remain in Procurement.</p>
 {result.awards.map(award=><details key={award.id}><summary>Frozen evaluation · {award.status.replaceAll('_',' ')}</summary>{award.evaluation.offers.map(offer=><OfferDetails key={offer.bid_id} offer={offer}/>)}</details>)}
 </>}
 {selected&&<FormDialogFrame title="Recommend auction award" onClose={()=>setSelected(null)} busy={busy} feedback={<ErrorMessage error={error}/>}><OfferDetails offer={selected}/><p>{selected.rank===1?'This is the leading eligible offer.':'This is a non-leading eligible offer. Explain the business reason; an independent approver must review it under the published award policy.'}</p><DialogForm onSubmit={submit} footer={<><FormActions><Button type="submit" disabled={busy}>Submit award for approval</Button><Button variant="secondary" onClick={()=>setSelected(null)}>Cancel</Button></FormActions></>}><FormField label="Selection justification" required><textarea required minLength={5} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></FormField></DialogForm></FormDialogFrame>}
 </section>;
}
