import {PublicSupplierRegistration} from '@/components/onboarding/public-registration';
export default async function Page({params}:{params:Promise<{slug:string}>}){const {slug}=await params;return <PublicSupplierRegistration key={slug} slug={slug}/>;}
