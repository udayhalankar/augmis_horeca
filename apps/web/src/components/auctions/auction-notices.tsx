'use client';
import {useMemo, useState} from 'react';
import {AlarmClock, Bell, BellOff, Gavel, Mail, MailCheck, MailX, ShieldCheck, Send} from 'lucide-react';
import './auction-notices.css';

export type Notice = {id: string; title: string; body: string; created_at: string; email_status: string};

type Kind = 'invitation' | 'reminder' | 'review' | 'update';
const KIND: Record<Kind, {label: string; icon: typeof Bell}> = {
  invitation: {label: 'Invitation', icon: Send},
  reminder: {label: 'Reminder', icon: AlarmClock},
  review: {label: 'Technical review', icon: ShieldCheck},
  update: {label: 'Auction update', icon: Gavel},
};
function kindOf(title: string): Kind {
  const t = title.toLowerCase();
  if (t.includes('invitation')) return 'invitation';
  if (t.includes('reminder')) return 'reminder';
  if (t.includes('technical') || t.includes('review')) return 'review';
  return 'update';
}
function split(title: string) { const i = title.indexOf(':'); return i > 0 ? {code: title.slice(0, i).trim(), text: title.slice(i + 1).trim()} : {code: '', text: title}; }
function dayLabel(d: Date) {
  const today = new Date(); const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(today) - start(d)) / 86400000);
  return diff === 0 ? 'Today' : diff === 1 ? 'Yesterday' : d.toLocaleDateString('en-IN', {weekday: 'long', day: '2-digit', month: 'short', year: 'numeric'});
}
function ago(d: Date) {
  const m = Math.round((Date.now() - d.getTime()) / 60000);
  if (m < 1) return 'just now'; if (m < 60) return `${m} min ago`; const h = Math.round(m / 60); if (h < 24) return `${h} h ago`;
  const days = Math.round(h / 24); return `${days} day${days === 1 ? '' : 's'} ago`;
}
function email(status: string) {
  const s = status.toLowerCase();
  if (s.includes('sent') || s.includes('delivered')) return {icon: MailCheck, tone: 'ok', label: 'Emailed'};
  if (s.includes('fail') || s.includes('bounce')) return {icon: MailX, tone: 'bad', label: 'Email failed'};
  if (s.includes('suppress')) return {icon: BellOff, tone: 'muted', label: 'Email suppressed (demo)'};
  return {icon: Mail, tone: 'muted', label: 'Email ' + status.replaceAll('_', ' ')};
}

const PAGE = 8;

export function AuctionNotices({notices}: {notices: Notice[]}) {
  const [filter, setFilter] = useState<'all' | Kind>('all');
  const [limit, setLimit] = useState(PAGE);
  const counts = useMemo(() => notices.reduce<Record<string, number>>((acc, n) => { const k = kindOf(n.title); acc[k] = (acc[k] || 0) + 1; return acc; }, {}), [notices]);
  const visible = useMemo(() => [...notices].filter(n => filter === 'all' || kindOf(n.title) === filter).sort((a, b) => b.created_at.localeCompare(a.created_at)), [notices, filter]);
  const days = useMemo(() => {
    const out: {label: string; items: Notice[]}[] = [];
    for (const n of visible.slice(0, limit)) { const label = dayLabel(new Date(n.created_at)); const last = out[out.length - 1]; if (last?.label === label) last.items.push(n); else out.push({label, items: [n]}); }
    return out;
  }, [visible, limit]);

  return <section className="panel notices" aria-labelledby="notices-title">
    <header className="notices-head">
      <div><h2 id="notices-title"><Bell aria-hidden="true"/>Auction notifications</h2><p>Invitations, reminders and status changes for auctions you are invited to. Times are shown in your local time.</p></div>
      {notices.length > 0 && <div className="notices-filters" role="group" aria-label="Filter notifications">
        <button type="button" aria-pressed={filter === 'all'} onClick={() => { setFilter('all'); setLimit(PAGE); }}>All<span>{notices.length}</span></button>
        {(Object.keys(KIND) as Kind[]).filter(k => counts[k]).map(k => <button key={k} type="button" aria-pressed={filter === k} onClick={() => { setFilter(k); setLimit(PAGE); }}>{KIND[k].label}<span>{counts[k]}</span></button>)}
      </div>}
    </header>
    {!notices.length && <div className="notices-empty"><BellOff aria-hidden="true"/><p>No auction notifications yet.</p></div>}
    {days.map(day => <div key={day.label} className="notices-day">
      <h3>{day.label}</h3>
      <ol>{day.items.map(n => {
        const kind = kindOf(n.title), {code, text} = split(n.title), Icon = KIND[kind].icon, when = new Date(n.created_at), mail = email(n.email_status), MailIcon = mail.icon;
        return <li key={n.id} className={`notice kind-${kind}`}>
          <span className="notice-icon"><Icon aria-hidden="true"/></span>
          <div className="notice-main">
            <div className="notice-title">{code && <span className="notice-code">{code}</span>}<strong>{text}</strong></div>
            <p>{n.body}</p>
            <div className="notice-meta">
              <time dateTime={n.created_at} title={when.toLocaleString()}>{when.toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'})} · {ago(when)}</time>
              <span className={`notice-mail tone-${mail.tone}`}><MailIcon aria-hidden="true"/>{mail.label}</span>
            </div>
          </div>
        </li>;
      })}</ol>
    </div>)}
    {visible.length > limit && <button type="button" className="notices-more" onClick={() => setLimit(l => l + PAGE)}>Show {Math.min(PAGE, visible.length - limit)} more · {visible.length - limit} older</button>}
  </section>;
}
