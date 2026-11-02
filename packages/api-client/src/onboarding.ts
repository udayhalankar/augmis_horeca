import type {Schema} from './index';
export type SupplierCompliance = {id:string;kind:string;filename:string;content_type:string;size_bytes:number;sha256:string;expires_on:string|null;status:string;version:number;review_note:string;verified_by:string|null;created_at:string};
export type SupplierApplication = {id:string;code:string;supplier_id:string|null;status:string;version:number;valid_until:string|null;created_at:string;updated_at:string;data:Record<string,unknown>;category_names?:string[];bank_account_masked:string;documents:SupplierCompliance[];history:{action:string;note:string;created_at:string;actor_id?:string|null}[];procurement_by?:string|null;finance_by?:string|null;approved_by?:string|null;duplicate_candidates?:{id:string;code:string;name:string}[]};
export type SupplierRegistrationSettings = {slug:string;title:string;is_enabled:boolean;validity_days:number;alert_days:number;version:number|null};
export type SupplierRegistration = {slug:string;title:string;schema:Schema;document_kinds:string[];categories:{id:string;name:string}[]};
export type OnboardingCatalog = Record<'settings'|'review'|'verify'|'approve'|'activate'|'link'|'details',Schema>;
export type SupplierExpiryAlert = {supplier_id:string;supplier_code:string;supplier_name:string;application_id:string;valid_until:string;days_remaining:number;severity:string;production_eligible:boolean};
export type SupplierOnboardingAccount = {supplier_id:string;supplier_version:number;production_eligible:boolean;registration:SupplierRegistrationSettings;application:SupplierApplication|null};
export const onboardingStatuses=['draft','submitted','changes_requested','procurement_reviewed','finance_validated','approved','active','rejected'] as const;
export const onboardingDocumentLabels:Record<string,string>={pan:'PAN evidence',gst:'GST certificate',registration:'Company registration',bank_proof:'Bank proof',compliance:'Compliance evidence',catalogue:'Product catalogue (optional)'};
export function supplierRecoveryKey(randomUUID:()=>string){return (randomUUID()+randomUUID()).replaceAll('-','');}
export function supplierDetailsForEdit(row:SupplierApplication|null){return {...row?.data,bank_account:null};}
/** Private receipt keys travel in headers, never URLs, logs, shared links or auth JWTs. */
export async function supplierIntake<T>(base:string,slug:string,key:string,path='',method='GET',body?:unknown):Promise<T>{
 const multipart=typeof FormData!=='undefined'&&body instanceof FormData;
 const response=await fetch(`${base.replace(/\/$/,'')}/public/suppliers/${encodeURIComponent(slug)}${path}`,{method,headers:{...(key?{'X-Onboarding-Key':key}:{}),...(!multipart&&body!==undefined?{'Content-Type':'application/json'}:{})},body:body===undefined?undefined:multipart?body as FormData:JSON.stringify(body),signal:AbortSignal.timeout(multipart?60000:15000)});
 const value=await response.json();if(!response.ok){const fields=value.error?.fields?.map((f:{field:string;message:string})=>`${f.field}: ${f.message}`).join('; ');throw new Error(fields||value.error?.message||'Supplier registration request failed.');}return value as T;
}
