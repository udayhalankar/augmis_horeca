'use client';
import Link from 'next/link';
import {useEffect,useState} from 'react';
import {Bell} from 'lucide-react';
import {api} from '@/lib/api';
export function NotificationLink(){
 const [count,setCount]=useState(0);
 useEffect(()=>{let active=true;const refresh=()=>{void api.request<{count:number}>('/work/unread-count').then(r=>{if(active)setCount(r.count);}).catch(()=>{});};refresh();const timer=setInterval(refresh,30000);return()=>{active=false;clearInterval(timer);};},[]);
 return <Link href="/work?tab=notifications" className="nx-bell" aria-label={`Notifications (${count} unread)`} title="Notifications"><Bell aria-hidden="true"/>{count>0&&<span className="nx-bell-count" aria-hidden="true">{count>99?'99+':count}</span>}</Link>;
}
