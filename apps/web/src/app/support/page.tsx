"use client";
import Link from 'next/link';
import {ServiceWorkspace} from '@/components/customer-service/workspace';
import {SessionProvider,useSession} from '@/components/session-provider';
function SupportContent(){const {user,loading}=useSession();return <main className="workspace-content">{loading?<p>Loading your account…</p>:user?<ServiceWorkspace portal/>:<section className="panel"><h1>Customer complaints & returns</h1><p>Sign in with your business customer account to register and track complaints.</p><Link href="/login?next=/support">Business customer login</Link><p>You can also use the private tracking link in your complaint confirmation email.</p></section>}</main>;}

export default function Support(){return <SessionProvider><SupportContent/></SessionProvider>;}
