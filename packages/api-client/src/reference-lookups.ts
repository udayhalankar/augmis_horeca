import type {Lookup,createApiClient} from './index';
/** One resource resolver for browser and native selectors, preserving API access scopes. */
export async function referenceLookup(client:ReturnType<typeof createApiClient>,resource:string,query:string):Promise<Lookup[]> {
 const params=new URLSearchParams(query);
 if(['roles','permissions','financial-years'].includes(resource)){
  const rows=await client.request<Record<string,unknown>[]>(`/admin/${resource}`);
  return rows.map(row=>({id:String(row.id||row.code),code:String(row.code||row.name),name:String(row.name||row.description),is_active:true}))
   .filter(row=>params.has('include')?row.id===params.get('include'):`${row.code} ${row.name}`.toLowerCase().includes((params.get('q')||'').toLowerCase()));
 }
 for(const [prefix,path] of [['operations-','operations'],['service-','service'],['fin-','finance'],['logistics-','logistics'],['srm-','srm'],['vendor-','supplier'],['wms-','wms']])
  if(resource.startsWith(prefix))return client.request<Lookup[]>(`/${path}/lookups/${resource.slice(prefix.length)}?${params}`);
 if(resource.startsWith('sales-'))return client.salesLookup(resource.slice(6),query);
 if(resource.startsWith('crm-'))return client.crmLookup(resource.slice(4),query);
 return client.lookup(resource,query);
}

export function localReferenceOptions(rows:Lookup[],query:string):Promise<Lookup[]> {
 const params=new URLSearchParams(query);if(params.has('include'))return Promise.resolve(rows.filter(row=>row.id===params.get('include')));
 const term=(params.get('q')||'').toLocaleLowerCase();const page=Math.max(1,Number(params.get('page')||1));
 return Promise.resolve(rows.filter(row=>`${row.code} ${row.name}`.toLocaleLowerCase().includes(term)).slice((page-1)*50,page*50));
}
