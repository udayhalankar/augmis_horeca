'use client';
import Link from 'next/link';
import {useSession} from '@/components/session-provider';
/** Shared entry point from a canonical business-record detail. */
export function RelatedDocuments({entity,id}:{entity:string;id:string}){
 const {user}=useSession();
 if(!user?.permissions.includes('documents.view'))return null;
 return <Link className="button-secondary" href={'/documents?'+new URLSearchParams({entity,id})}>Related documents</Link>;
}
