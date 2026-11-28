import {ProcurementWorkspace} from '@/components/procurement/workspace';
export default async function Page({searchParams}:{searchParams:Promise<{section?:string;reference?:string}>}){const p=await searchParams;return <ProcurementWorkspace area="purchasing" section={p.section} search={p.reference}/>;}
