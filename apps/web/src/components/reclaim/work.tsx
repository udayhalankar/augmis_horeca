"use client";
/* RECLAIM work (offering services): requests that match my services and cities, my responses, and one request with my response. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, CheckCircle2, MapPin, Phone} from "lucide-react";
import {api} from "@/lib/api";
import {PortalFrame, Problem, StatusBanner, day, rupees, usePortal} from "./portal";
import {CaseCard, StatusPill, type CaseSummary} from "./requests";

type MyResponse = {id: string; price: string; message: string; available_on: string | null; status: "sent" | "withdrawn" | "accepted" | "declined"; created_at: string};
type Work = {open: CaseSummary[]; answered: (CaseSummary & {my_response: MyResponse})[]; subscription: {needed: boolean; until: string | null; fee: string}};
const RESPONSE = {sent: "Waiting for the requester", withdrawn: "Withdrawn", accepted: "You were chosen", declined: "Another provider was chosen"};

export function ReclaimWork() { return <PortalFrame><WorkPage/></PortalFrame>; }

function WorkPage() {
  const {me} = usePortal(); const [w, setW] = useState<Work | null>(null); const [error, setError] = useState<unknown>(null); const [tab, setTab] = useState<"open" | "answered">("open");
  useEffect(() => { if (me.can_offer) void api.request<Work>("/reclaim/portal/work").then(setW).catch(setError); }, [me.can_offer]);
  if (!me.can_offer) return <><h1>Work</h1><StatusBanner me={me}/><p className="muted">You can respond to requests once RECLAIM approves your application to offer services.</p>
    {me.can_apply && <Link className="button-primary" href="/reclaim-portal/offer">Apply to offer services</Link>}</>;
  return <><h1>Work</h1><Problem error={error}/>
    {w?.subscription.needed && (w.subscription.until ? <p className="rcl-note is-good">Subscription paid until {day(w.subscription.until)}.</p>
      : <div className="rcl-status is-returned" role="status"><div><strong>Requests for poojas and rites are hidden until you subscribe.</strong><p>The subscription is {rupees(w.subscription.fee)} a month. Contact RECLAIM to pay; online payment arrives in the next release.</p></div></div>)}
    <div className="rcl-tabs" role="tablist" aria-label="Work">{([["open", `Requests for me (${w?.open.length ?? 0})`], ["answered", `My responses (${w?.answered.length ?? 0})`]] as const).map(([key, label]) =>
      <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{label}</button>)}</div>
    {!w && !error && <p>Loading…</p>}
    {w && tab === "open" && (w.open.length ? <div className="rcl-stack">{w.open.map(c => <CaseCard key={c.id} c={c} href={`/reclaim-portal/work/${c.id}`} extra={c.budget ? <p className="rcl-meta">Budget {rupees(c.budget)}</p> : null}/>)}</div>
      : <section className="rcl-card rcl-empty"><p>No open requests in your services and cities right now.</p></section>)}
    {w && tab === "answered" && (w.answered.length ? <div className="rcl-stack">{w.answered.map(c => <CaseCard key={c.id} c={c} href={`/reclaim-portal/work/${c.id}`}
        extra={<p className="rcl-meta">Your price {rupees(c.my_response.price)} · {RESPONSE[c.my_response.status]}</p>}/>)}</div>
      : <section className="rcl-card rcl-empty"><p>You have not responded to any request yet.</p></section>)}</>;
}

type WorkCase = CaseSummary & {my_response: MyResponse | null; requester?: {name: string; phone: string; address: string}; payment_pending: boolean};

export function ReclaimWorkCase() { return <PortalFrame><WorkCasePage/></PortalFrame>; }

function WorkCasePage() {
  const {id} = useParams<{id: string}>(); const [c, setC] = useState<WorkCase | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const [v, setV] = useState({price: "", message: "", available_on: ""});
  const load = useCallback(() => api.request<WorkCase>(`/reclaim/portal/work/${id}`).then(setC).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function send(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { setC(await api.request<WorkCase>(`/reclaim/portal/work/${id}/responses`, "POST", {...v, available_on: v.available_on || null})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function withdraw() {
    setBusy(true); setError(null);
    try { setC(await api.request<WorkCase>(`/reclaim/portal/work/${id}/withdraw`, "POST", {})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const back = <Link className="button-text rcl-back" href="/reclaim-portal/work"><ArrowLeft aria-hidden="true"/>Work</Link>;
  if (!c) return <>{back}<Problem error={error}/>{!error && <p>Loading…</p>}</>;
  const r = c.my_response; const canSend = c.status === "open" && (!r || r.status === "withdrawn" || r.status === "declined");
  const today = new Date().toISOString().slice(0, 10);
  return <>{back}<div className="rcl-title"><div><p className="rcl-eyebrow">{c.code} · {c.service}</p><h1>{c.title}</h1></div><StatusPill c={c}/></div><Problem error={error}/>
    {r?.status === "accepted" && <section className="rcl-card rcl-chosen"><h2><CheckCircle2 aria-hidden="true"/>You were chosen</h2><p>Your price {rupees(r.price)}{r.available_on && ` · ${day(r.available_on)}`}</p>
      {c.requester ? <><p className="rcl-contact"><Phone aria-hidden="true"/><a href={`tel:+91${c.requester.phone}`}>{c.requester.name}: {c.requester.phone}</a></p>{c.requester.address && <p><MapPin aria-hidden="true"/> {c.requester.address}</p>}
          {c.model === "subscription" && <p className="muted">Agree the details and payment directly with {c.requester.name}.</p>}</>
        : c.payment_pending ? <p className="muted">The requester pays through RECLAIM first. Contact details are exchanged once it is paid. (Payments arrive in the next RECLAIM release.)</p> : null}</section>}
    {c.details && <section className="rcl-card"><dl className="rcl-facts">{([["Where", `${c.locality}, ${c.city}`], ["Preferred date", c.preferred_date ? day(c.preferred_date) : "Flexible"],
      ["Budget", rupees(c.budget)], ["Details", c.details]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
      <p className="muted">The requester&apos;s name, phone and exact address are shared only with the provider they choose.</p></section>}
    {r && r.status !== "accepted" && <section className="rcl-card"><h2>Your response</h2><p>{rupees(r.price)}{r.available_on && ` · ${day(r.available_on)}`} · {RESPONSE[r.status]}</p><p>{r.message}</p>
      {r.status === "sent" && <div><button type="button" className="button-secondary" disabled={busy} onClick={() => void withdraw()}>Withdraw my response</button></div>}</section>}
    {canSend && <form method="post" className="rcl-card" onSubmit={e => void send(e)}><h2>Send your price</h2><fieldset disabled={busy} className="rcl-plain"><div className="rcl-fields">
      <label>Your price in ₹<input type="number" inputMode="decimal" required min={0} step="1" value={v.price} onChange={e => setV({...v, price: e.target.value})}/>
        <small>{c.model === "subscription" ? "Paid to you directly by the requester." : "Paid through RECLAIM; RECLAIM's commission comes from it."}</small></label>
      <label>Date you can do it<input type="date" min={today} value={v.available_on} onChange={e => setV({...v, available_on: e.target.value})}/></label>
      <label className="rcl-wide">Message<textarea required rows={4} minLength={10} maxLength={1500} value={v.message} onChange={e => setV({...v, message: e.target.value})}/><small>What you will do and what is included. No phone numbers: they are exchanged when you are chosen.</small></label>
    </div><div className="form-actions"><button className="button-primary">{busy ? "Sending…" : "Send"}</button></div></fieldset></form>}</>;
}
