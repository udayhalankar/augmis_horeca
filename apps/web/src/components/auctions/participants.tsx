'use client';
import {useCallback,useEffect,useState} from 'react';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import type {Auction,AuctionParticipant,AuctionParticipants,AuctionCoverage,AuctionQuestion,Lookup} from '@nexahoreca/api-client';
import {hasUnselectedReference} from '@nexahoreca/shared';
import {api} from '@/lib/api';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button,FormActions} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';
import {ReferenceInput} from '@/components/ui/reference-input';

function RemoteReference({label,path,value,onChange}:{label:string;path:string;value:string;onChange:(value:string)=>void}){
 const load=useCallback((params:string)=>api.request<Lookup[]>(path+'?'+params),[path]);
 return <FormField label={label} required><ReferenceInput label={label} required value={value} loadOptions={load} onChange={v=>onChange(String(v||''))}/></FormField>;
}

function CapabilityReference({label,value,options,onChange,required}:{label:string;value:string;options:Lookup[];onChange:(value:string)=>void;required:boolean}){
 const load=useCallback(async(params:string)=>{const p=new URLSearchParams(params),q=(p.get('q')||'').toLowerCase();return options.filter(r=>p.has('include')?r.id===p.get('include'):(r.code+' '+r.name).toLowerCase().includes(q)).slice((Number(p.get('page')||1)-1)*50,Number(p.get('page')||1)*50);},[options]);
 return <ReferenceInput label={label} required={required} value={value} loadOptions={load} onChange={v=>onChange(String(v||''))}/>;
}

export function AuctionParticipantsPanel({auction}:{auction:Auction}){
 const [data,setData]=useState<AuctionParticipants|null>(null),[error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const [inviting,setInviting]=useState(false),[supplier,setSupplier]=useState(''),[contact,setContact]=useState('');
 const [review,setReview]=useState<AuctionParticipant|null>(null),[decision,setDecision]=useState('qualified'),[note,setNote]=useState(''),[coverage,setCoverage]=useState<AuctionCoverage[]>([]);
 const [question,setQuestion]=useState<AuctionQuestion|null>(null),[answer,setAnswer]=useState('');
 const base='/auctions/'+auction.id;
 const load=useCallback(async()=>{try{setData(await api.request<AuctionParticipants>(base+'/participants'));}catch(e){setError(e);}},[base]);
 useEffect(()=>{const timer=setTimeout(()=>void load(),0);return()=>clearTimeout(timer);},[load,auction.revision]);
 async function send(path:string,body:object){setBusy(true);setError(null);try{await api.request(base+path,'POST',{command_id:crypto.randomUUID(),...body});setInviting(false);setReview(null);setQuestion(null);await load();}catch(e){setError(e);}finally{setBusy(false);}}
 return <section><TableHeader title="Supplier qualification & invitations" actions={<><Button variant="secondary" disabled={busy} onClick={()=>void load()}>Refresh participants</Button>{data?.can_invite&&<Button onClick={()=>{setSupplier('');setContact('');setInviting(true);}}>Invite supplier contact</Button>}</>}/><ErrorMessage error={error}/>
 {data?.setup_issue&&<p role="status">{data.setup_issue}</p>}<p>Qualification records map each product category to the supplier’s approved capabilities. Confirmation includes explicit acceptance of this revision’s fixed terms.</p>
 {data&&<DataTable label="Auction participants"><thead><tr><th>Supplier / contact</th><th>Revision</th><th>Technical</th><th>Participation / invitation email</th><th>Terms</th><th>Eligibility</th><th>Actions</th></tr></thead><tbody>{data.items.map(p=><tr key={p.id}><td>{p.supplier}<br/>{p.contact} · {p.email}</td><td>{p.revision}</td><td>{p.qualification}</td><td>{p.participation}<br/>Email: {p.invitation_email_status?.replaceAll('_',' ')||'Pending'}</td><td>{p.terms_accepted?'Accepted':'Pending'}</td><td>{p.ready_to_bid?'Ready for bidding':p.eligibility_reasons.join(' ')}{p.evidence?.note&&<details><summary>Technical assessment</summary><p>{p.evidence.reviewer}: {p.evidence.note}</p></details>}</td><td>{data.can_qualify&&p.revision===auction.revision&&p.participation!=='revoked'&&<><Button variant="text" onClick={()=>{setReview(p);setDecision('qualified');setNote('');setCoverage(p.evidence?.coverage||[]);}}>Review qualification</Button><Button variant="text" onClick={()=>{setReview(p);setDecision('revoke');setNote('');}}>Withdraw invitation</Button></>}</td></tr>)}</tbody></DataTable>}
 <h3>Pre-bid clarifications</h3><p>Published answers are shared with eligible invited suppliers. A change to specifications or commercial rules requires a controlled revision.</p>
 {data?.clarifications.map(q=><section key={q.id}><p><strong>Question:</strong> {q.question}</p><p><strong>Shared answer:</strong> {q.answer||'Awaiting buyer response'}</p>{data.can_qualify&&!q.answer&&<Button variant="secondary" onClick={()=>{setQuestion(q);setAnswer('');}}>Publish shared clarification</Button>}</section>)}
 {inviting&&<FormDialogFrame title="Invite supplier contact" busy={busy} onClose={()=>setInviting(false)} feedback={<ErrorMessage error={error}/>}><DialogForm onSubmit={e=>{e.preventDefault();if(!hasUnselectedReference([supplier,contact]))void send('/participants',{revision:auction.revision,supplier_id:supplier,contact_id:contact});}} footer={<><FormActions><Button type="submit" disabled={busy||!supplier||!contact}>Send invitation</Button><Button variant="secondary" onClick={()=>setInviting(false)}>Cancel</Button></FormActions></>}><RemoteReference label="Approved supplier" path={base+'/candidates'} value={supplier} onChange={v=>{setSupplier(v);setContact('');}}/>{supplier&&!hasUnselectedReference(supplier)&&<RemoteReference label="Designated supplier contact" path={base+'/contacts/'+supplier} value={contact} onChange={setContact}/>}<p>The contact needs an active supplier portal login linked to this Supplier Master. Technical qualification is reviewed after invitation.</p></DialogForm></FormDialogFrame>}
 {review&&<FormDialogFrame title={decision==='revoke'?'Withdraw invitation':'Technical qualification · '+review.supplier} busy={busy} onClose={()=>setReview(null)} feedback={<ErrorMessage error={error}/>}><DialogForm onSubmit={e=>{e.preventDefault();if(!coverage.some(r=>hasUnselectedReference(r.supplier_category_id)))void send('/participants/'+review.id+'/'+(decision==='revoke'?'revoke':'qualify'),{version:review.version,note,...(decision==='revoke'?{}:{decision,coverage})});}} footer={<><FormActions><Button type="submit" disabled={busy}>Save assessment</Button><Button variant="secondary" onClick={()=>setReview(null)}>Cancel</Button></FormActions></>}>
 {decision!=='revoke'&&<><FormField label="Technical decision" required><select value={decision} onChange={e=>setDecision(e.target.value)}><option value="qualified">Qualified</option><option value="rejected">Rejected</option><option value="pending">Needs further evidence</option></select></FormField>{data?.requirements.map(r=><FormField key={r.id} label={'Supplier capability for '+r.name} required={decision==='qualified'}><CapabilityReference label={'Supplier capability for '+r.name} required={decision==='qualified'} value={coverage.find(c=>c.product_category_id===r.id)?.supplier_category_id||''} options={review.supplier_categories||[]} onChange={value=>setCoverage(previous=>[...previous.filter(c=>c.product_category_id!==r.id),{product_category_id:r.id,supplier_category_id:String(value||'')}])}/></FormField>)}</>}
 <FormField label={decision==='revoke'?'Withdrawal reason':'Technical evidence and category mapping rationale'} required><textarea required maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></FormField><p>Changing the technical decision resets the supplier’s confirmation and accepted terms.</p></DialogForm></FormDialogFrame>}
 {question&&<FormDialogFrame title="Publish common clarification" busy={busy} onClose={()=>setQuestion(null)} feedback={<ErrorMessage error={error}/>}><DialogForm onSubmit={e=>{e.preventDefault();void send('/questions/'+question.id+'/answer',{version:question.version,answer});}} footer={<><FormActions><Button type="submit" disabled={busy}>Publish answer to participants</Button><Button variant="secondary" onClick={()=>setQuestion(null)}>Cancel</Button></FormActions></>}><p>{question.question}</p><p>Do not include supplier identities or confidential commercial information. All eligible participants receive the same answer.</p><FormField label="Shared answer" required><textarea required minLength={5} maxLength={4000} value={answer} onChange={e=>setAnswer(e.target.value)}/></FormField></DialogForm></FormDialogFrame>}
 </section>;
}
