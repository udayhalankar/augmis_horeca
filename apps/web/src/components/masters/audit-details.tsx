"use client";
import {useState} from 'react';
import type {AdminRecord} from '@nexahoreca/api-client';
import {auditAction,auditChanges,auditLabel,auditValue} from '@nexahoreca/shared';
import {RecordDialog} from '@/components/ui/record-dialog';
const entities:Record<string,string>={work_rules:'Exception rule',work_tasks:'Task',sales_orders:'Sales order',procurement_documents:'Procurement document',uoms:'Unit of measure',auth_sessions:'Sign-in session'};
export function auditEntity(item:AdminRecord):string{
 const source=(item.after_data||item.before_data||{}) as Record<string,unknown>;
 const values=(source.values||source) as Record<string,unknown>;
 const refs=(item.reference_labels||{}) as Record<string,string>;
 const title=values.full_name||values.name||values.company_name||values.code||values.title||(String(item.entity_type)==='work_rules'?auditValue(values.kind,'kind'):undefined)||refs[String(item.entity_id||'')];
 const type=entities[String(item.entity_type)]||auditLabel(String(item.entity_type||'Activity'));
 return title?type+' · '+String(title):type;
}
export function AuditActor({item}:{item:AdminRecord}){
 const roles=Array.isArray(item.actor_roles)?item.actor_roles.map(r=>auditLabel(String(r))).join(', '):'';
 return <><strong>{String(item.actor_name||(item.actor_id?'User (name unavailable)':String(item.action)==='auth.login_failed'?'Unauthenticated activity':'System / background process'))}</strong>{roles&&<small>{roles}</small>}<small>{item.ip_address?'IP: '+String(item.ip_address):'IP not recorded'}</small></>;
}
export function AuditDetails({item}:{item:AdminRecord}){
 const [open,setOpen]=useState(false);
 const changes=auditChanges(item.before_data,item.after_data),fields=changes.filter(r=>!r.technical),technical=changes.filter(r=>r.technical);
 const refs=(item.reference_labels||{}) as Record<string,string>;
 const references=(value:unknown):string[]=>Array.isArray(value)?value.flatMap(references):typeof value==='string'&&/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(value)?[value]:[];
 const referenceChanges=fields.filter(c=>references(c.before).length||references(c.after).length);
 const created=item.before_data==null&&item.after_data!=null,removed=item.after_data==null&&item.before_data!=null;
 const summary=fields.length?`${fields.length} ${fields.length===1?'field':'fields'} ${created?'recorded':removed?'removed':'changed'}`:technical.length?'Internal tracking updated':'No field changes recorded';
 return <><span className="audit-summary">{summary}</span><button className="button-text" onClick={()=>setOpen(true)}>{item.before_data||item.after_data?'View changes':'View details'}</button>{open&&<RecordDialog title="Activity details" onClose={()=>setOpen(false)}><div className="audit-readable">
 <div className="audit-activity-heading"><span className="badge">{auditAction(item.action)}</span><h3>{auditEntity(item)}</h3><p>{new Date(String(item.created_at)).toLocaleString()}</p><AuditActor item={item}/></div>
 <section aria-label="Changed fields"><h3>{created?'Recorded details':removed?'Removed details':'What changed'}</h3><p className="muted">{summary}.{technical.length>0&&' Internal tracking fields are separated below.'}</p>
 {fields.length>0&&<div className="audit-change-list">{fields.map(change=><article className="audit-change-row" key={change.path}><h4>{change.label}</h4>{!created&&<div><span className="audit-value-label">Previous value</span><p>{auditValue(change.before,change.path,refs)}</p></div>}{!removed&&<div className="audit-new-value"><span className="audit-value-label">{created?'Value':'New value'}</span><p>{auditValue(change.after,change.path,refs)}</p></div>}</article>)}</div>}
 </section><p className="muted audit-reference-note">User and linked-record names use current display names. Original record references remain available below.</p>
 <details className="audit-technical"><summary>Technical details</summary><dl><dt>Activity code</dt><dd>{String(item.action)}</dd><dt>Record reference</dt><dd>{String(item.entity_id||'Not recorded')}</dd><dt>User reference</dt><dd>{String(item.actor_id||'No authenticated user recorded')}</dd><dt>Recorded role codes</dt><dd>{Array.isArray(item.actor_roles)&&item.actor_roles.length?item.actor_roles.join(", "):"Not recorded"}</dd><dt>Request reference</dt><dd>{String(item.request_id||'Not recorded')}</dd></dl>{technical.map(change=><div className="audit-technical-change" key={change.path}><strong>{change.label}</strong><p>Previous: {change.before==null?'Not set':String(change.before)}</p><p>New: {change.after==null?'Not set':String(change.after)}</p></div>)}{referenceChanges.map(change=><div className="audit-technical-change" key={change.path}><strong>{change.label} references</strong><p>Previous: {references(change.before).join(', ')||'Not set'}</p><p>New: {references(change.after).join(', ')||'Not set'}</p></div>)}</details>
 </div></RecordDialog>}</>;
}
