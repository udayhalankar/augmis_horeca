import {ProcurementWorkspace} from '@/components/procurement/workspace';
export default async function Page({searchParams}:{searchParams:Promise<{area?:string;section?:string;reference?:string}>}){const p=await searchParams;return <ProcurementWorkspace area={p.area} section={p.section} search={p.reference}/>;}
