/** Readable, lossless audit comparisons; storage snapshots are never modified. */
export type AuditChange={path:string;label:string;before:unknown;after:unknown;technical:boolean};
const internal=new Set(['id','company_id','version','created_at','updated_at','created_by','updated_by','fingerprint','payload_hash','request_id']);
const labels:Record<string,string>={is_active:'Active',enabled:'Enabled',last_run_at:'Last checked',due_hours:'Task due after (hours)',lead_days:'Alert lead time (days)',email_enabled:'Email notifications',escalation_role:'Escalate to',escalation_hours:'Escalate after (hours)',role:'Assigned role',kind:'Type',role_ids:'Assigned roles',permissions:'Permissions',uom_id:'Unit of measure',gst_rate:'GST rate (%)',gstin:'GSTIN',pan:'PAN',hsn_sac:'HSN / SAC',full_name:'Full name',tax_rate:'Tax rate (%)'};
export function auditLabel(key:string):string{return labels[key]||key.replace(/_ids?$/,'').replaceAll('_',' ').replaceAll('-',' ').replace(/\b(gst|uom|sku|hsn|sac|gps|po|so|rfq|rma|sla|ip|cod)\b/gi,s=>s.toUpperCase()).replace(/^./,s=>s.toUpperCase());}
function object(v:unknown):v is Record<string,unknown>{return !!v&&typeof v==='object'&&!Array.isArray(v);}
function normalized(v:unknown,key:string):unknown{
 if(Array.isArray(v)){const values=v.map(x=>normalized(x,key));return ['roles','role_ids','permissions','category_ids'].includes(key)?values.sort((a,b)=>String(a).localeCompare(String(b))):values;}
 return object(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,normalized(v[k],k)])):v===''?null:v??null;
}
export function auditChanges(before:unknown,after:unknown):AuditChange[]{
 const result:AuditChange[]=[];
 function walk(a:unknown,b:unknown,path:string[],depth=0){
  const key=path.at(-1)||'';
  if(JSON.stringify(normalized(a,key))===JSON.stringify(normalized(b,key)))return;
  const parent=path.length?path:[];
  if(depth<20&&(object(a)||object(b))&&(!a||object(a))&&(!b||object(b))){
   const left=object(a)?a:{},right=object(b)?b:{};
   for(const k of new Set([...Object.keys(left),...Object.keys(right)]))walk(left[k],right[k],[...parent,k],depth+1);
  }else if(depth<20&&(Array.isArray(a)||Array.isArray(b))&&[...(Array.isArray(a)?a:[]),...(Array.isArray(b)?b:[])].some(object)){
   const left=Array.isArray(a)?a:[],right=Array.isArray(b)?b:[];
   for(let i=0;i<Math.max(left.length,right.length);i++)walk(left[i],right[i],[...parent,String(i+1)],depth+1);
  }else if(!(a==null&&(b==null||b===''))){
   result.push({path:path.join('.'),label:path.filter(p=>p!=='values').map(p=>/^\d+$/.test(p)?'Item '+p:auditLabel(p)).join(' → ')||'Details',before:a,after:b,technical:internal.has(key)||path.some(p=>internal.has(p))});
  }
 }
 walk(before,after,[]);return result;
}
export function auditAction(action:unknown):string{
 const raw=String(action||'');const special:Record<string,string>={'auth.login':'Signed in','auth.logout':'Signed out','auth.login_failed':'Sign-in failed','auth.refresh':'Session renewed','auth.refresh_reuse':'Session revoked: reused refresh token','security.password_changed':'Password changed','users.password_set':'Password updated'};
 return special[raw]||auditLabel(raw.split('.').at(-1)||'Activity');
}
const enumFields=new Set(['status','kind','roles','role_ids','role','escalation_role','scope','source','classification','area_type','disposition','outcome','decision','price_type','tax_status']);
export function auditValue(value:unknown,path:string,references:Record<string,string>={}):string{
 const key=path.split('.').at(-1)||'';
 if(value==null||value==='')return 'Not set';
 if(value==='[redacted]')return 'Protected value';
 if(typeof value==='boolean')return value?'Yes':'No';
 if(typeof value==='number')return value.toLocaleString(undefined,{maximumFractionDigits:20});
 if(Array.isArray(value))return value.length?value.map(v=>auditValue(v,path,references)).join(' · '):'No entries';
 if(object(value))return Object.entries(value).map(([k,v])=>auditLabel(k)+': '+auditValue(v,k,references)).join('; ')||'No details';
 const text=String(value);
 if(references[text])return references[text];
 if(/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(text))return 'Linked record (reference unavailable)';
 if(/^\d{4}-\d{2}-\d{2}T/.test(text)&&!Number.isNaN(Date.parse(text)))return new Date(text).toLocaleString();
 if(/^\d{4}-\d{2}-\d{2}$/.test(text)){const [y,m,d]=text.split('-').map(Number);return new Date(y,m-1,d).toLocaleDateString();}
 if(/(amount|price|cost|balance|limit|quantity|factor|rate|percent|margin|stock|level|hours|days|weight|distance|metres|potential)/.test(key)&&/^-?\d+(?:\.\d+)?$/.test(text)){const [integer,decimal]=text.split('.');const fraction=decimal?.replace(/0+$/,'');return integer.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(fraction?'.'+fraction:'');}
 return enumFields.has(key)?auditLabel(text):text;
}
