'use client';
import Link from 'next/link';
import {useEffect,useState} from 'react';
import {api} from '@/lib/api';
export function NotificationLink(){
 const [count,setCount]=useState(0);
 useEffect(()=>{let active=true;const refresh=()=>{void api.request<{count:number}>('/work/unread-count').then(r=>{if(active)setCount(r.count);}).catch(()=>{});};refresh();const timer=setInterval(refresh,30000);return()=>{active=false;clearInterval(timer);};},[]);
 return <Link href="/work?tab=notifications" aria-label={`Notifications (${count} unread)`}>Notifications{count>0?` (${count})`:''}</Link>;
}
