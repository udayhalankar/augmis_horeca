"use client";
/* RECLAIM work (offering services): requests that match my services and cities, my responses, and one request with my response. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, CheckCircle2, MapPin, Phone} from "lucide-react";
import {api} from "@/lib/api";
import {PortalFrame, Problem, StatusBanner, day, rupees, usePortal} from "./portal";
import {CaseCard, StatusPill, careFacts, when, type CaseSummary} from "./requests";
import {JobPanel, type Job} from "./job";
import {History, type Event} from "./history";
import {DayPicker} from "./pickers";
import {ReviewItem, type Review} from "./profile";

type MyResponse = {id: string; price: string; kind: "accept" | "counter"; included: string[]; note: string; available_on: string | null; status: "sent" | "withdrawn" | "accepted" | "declined"; created_at: string};
type Work = {open: CaseSummary[]; answered: (CaseSummary & {my_response: MyResponse})[]; subscription: {needed: boolean; until: string | null; fee: string}};
const RESPONSE = {sent: "Waiting for the requester", withdrawn: "Withdrawn", accepted: "You were chosen", declined: "Another provider was chosen"};

export function ReclaimWork() { return <PortalFrame><WorkPage/></PortalFrame>; }

function WorkPage() {
  const {me} = usePortal(); const [w, setW] = useState<Work | null>(null); const [error, setError] = useState<unknown>(null); const [tab, setTab] = useState<"open" | "answered">("open");
  useEffect(() => { if (me.can_offer) void api.request<Work>("/reclaim/portal/work").then(setW).catch(setError); }, [me.can_offer]);
  if (!me.can_offer) return <><h1>Work</h1><StatusBanner me={me}/><p className="muted">You can respond to requests once SevaSutra approves your application to offer services.</p>
    {me.can_apply && <Link className="button-primary" href="/reclaim-portal/offer">Apply to offer services</Link>}</>;
  return <><h1>Work</h1><Problem error={error}/>
    {w?.subscription.needed && (w.subscription.until ? <p className="rcl-note is-good">Subscription paid until {day(w.subscription.until)}.</p>
      : <div className="rcl-status is-returned" role="status"><div><strong>Requests for poojas and rites are hidden until you subscribe.</strong><p>The subscription is {rupees(w.subscription.fee)} a month. Contact SevaSutra to pay; online payment arrives in the next release.</p></div></div>)}
    <div className="rcl-tabs" role="tablist" aria-label="Work">{([["open", `Requests for me (${w?.open.length ?? 0})`], ["answered", `My responses (${w?.answered.length ?? 0})`]] as const).map(([key, label]) =>
      <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{label}</button>)}</div>
    {!w && !error && <p>Loading…</p>}
    {w && tab === "open" && (w.open.length ? <div className="rcl-stack">{w.open.map(c => <CaseCard key={c.id} c={c} href={`/reclaim-portal/work/${c.id}`} extra={c.budget ? <p className="rcl-meta">Budget {rupees(c.budget)}</p> : null}/>)}</div>
      : <section className="rcl-card rcl-empty"><p>No open requests in your services and cities right now.</p></section>)}
    {w && tab === "answered" && (w.answered.length ? <div className="rcl-stack">{w.answered.map(c => <CaseCard key={c.id} c={c} href={`/reclaim-portal/work/${c.id}`}
        extra={<p className="rcl-meta">Your price {rupees(c.my_response.price)} · {RESPONSE[c.my_response.status]}</p>}/>)}</div>
      : <section className="rcl-card rcl-empty"><p>You have not responded to any request yet.</p></section>)}</>;
}

type WorkCase = CaseSummary & {included_options: Record<string, string>; my_response: MyResponse | null; requester?: {name: string; phone: string; address: string}; payment_pending: boolean; job: Job | null; history?: Event[]; review: Review | null; can_reply: boolean};

export function ReclaimWorkCase() { return <PortalFrame><WorkCasePage/></PortalFrame>; }

function WorkCasePage() {
  const {id} = useParams<{id: string}>(); const [c, setC] = useState<WorkCase | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const [v, setV] = useState({price: "", available_on: "", included: [] as string[], note: ""}); const [mode, setMode] = useState<"choose" | "confirm" | "terms">("choose");
  const [dateOpen, setDateOpen] = useState(false);
  const load = useCallback(() => api.request<WorkCase>(`/reclaim/portal/work/${id}`).then(setC).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function send(body: unknown) {
    setBusy(true); setError(null);
    try { setC(await api.request<WorkCase>(`/reclaim/portal/work/${id}/responses`, "POST", body)); setMode("choose"); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const offer = (e: FormEvent) => { e.preventDefault(); void send({kind: "counter", price: v.price, available_on: v.available_on || null, included: v.included, note: v.note.trim()}); };
  async function withdraw() {
    setBusy(true); setError(null);
    try { setC(await api.request<WorkCase>(`/reclaim/portal/work/${id}/withdraw`, "POST", {})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const back = <Link className="button-text rcl-back" href="/reclaim-portal/work"><ArrowLeft aria-hidden="true"/>Work</Link>;
  if (!c) return <>{back}<Problem error={error}/>{!error && <p>Loading…</p>}</>;
  const r = c.my_response; const canSend = c.status === "open" && (!r || r.status === "withdrawn" || r.status === "declined");
  const today = new Date().toISOString().slice(0, 10); const ahead = new Date(); ahead.setDate(ahead.getDate() + 364); const yearAhead = ahead.toISOString().slice(0, 10);
  return <>{back}<div className="rcl-title"><div><p className="rcl-eyebrow">{c.code} · {c.service}</p><h1>{c.title}</h1></div><StatusPill c={c}/></div>{mode !== "terms" && <Problem error={error}/>}
    {r?.status === "accepted" && <section className="rcl-card rcl-chosen"><h2><CheckCircle2 aria-hidden="true"/>You were chosen</h2><p>Your price {rupees(r.price)}{r.available_on && ` · ${day(r.available_on)}`}</p>
      {c.requester ? <><p className="rcl-contact"><Phone aria-hidden="true"/><a href={`tel:${c.requester.phone}`}>{c.requester.name}: {c.requester.phone}</a></p>{c.requester.address && <p><MapPin aria-hidden="true"/> {c.requester.address}</p>}
          <p className="muted">Agree the timing and any details directly with {c.requester.name}. Payment goes through SevaSutra.</p></>
        : c.payment_pending ? <p className="muted">Waiting for the requester to deposit the payment with SevaSutra. Contact details are shared, and you can start, once it is deposited.</p> : null}</section>}
    {c.review && <section className="rcl-card" id="review"><h2>The requester&apos;s rating</h2><ul className="rcl-reviews"><ReviewItem r={c.review} by="You"/></ul>
      {c.can_reply && <ReplyForm caseId={c.id} onDone={x => setC(x as WorkCase)}/>}</section>}
    {c.job && r && <JobPanel job={c.job} side="provider" caseId={c.id} status={c.status} other="The requester" onChange={setC as (x: unknown) => void}/>}
    {c.details && <section className="rcl-card"><dl className="rcl-facts">{([["Where", `${c.locality}, ${c.city}`], ...(c.starts_at ? careFacts(c) : [["Preferred date", c.preferred_date ? day(c.preferred_date) : "Flexible"]]),
      ["Budget", rupees(c.budget)], ["Details", c.details]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
      {!c.requester && <p className="muted">The requester&apos;s name, phone and exact address are shared only with the provider they choose.</p>}</section>}
    {r && r.status !== "accepted" && <section className="rcl-card"><h2>Your response</h2><p><strong>{r.kind === "accept" ? "Accepted as posted" : "Your terms"}</strong>: {rupees(r.price)}{r.available_on && ` · ${day(r.available_on)}`} · {RESPONSE[r.status]}</p>
      {r.included.length > 0 && <p className="muted">Includes: {r.included.join(", ")}</p>}{r.note && <p>“{r.note}”</p>}
      {r.status === "sent" && <div><button type="button" className="button-secondary" disabled={busy} onClick={() => void withdraw()}>Withdraw my response</button></div>}</section>}
    {canSend && mode !== "terms" && <section className="rcl-card rcl-respond"><h2>Respond</h2>
      <p>{c.budget ? <>The requester offers <strong>{rupees(c.budget)}</strong></> : <>No budget was given (an older request); send your price</>}{c.starts_at && c.ends_at ? <> for care from <strong>{when(c.starts_at)}</strong> to <strong>{when(c.ends_at)}</strong></> : c.preferred_date ? <> for <strong>{day(c.preferred_date)}</strong></> : ", date flexible"}.
        {c.model === "subscription" ? " The requester pays through SevaSutra; you receive it all when they accept your work." : " The requester pays through SevaSutra; you receive it, less SevaSutra's commission, when they accept your work."}</p>
      {mode === "confirm" ? <span className="rcl-confirm">Accept this request at {rupees(c.budget)}?<button type="button" className="button-primary" disabled={busy} onClick={() => void send({kind: "accept"})}>Yes, accept</button>
          <button type="button" className="button-text" onClick={() => setMode("choose")}>No</button></span>
        : <div className="rcl-row">{c.budget && <button type="button" className="button-primary" onClick={() => setMode("confirm")}>Accept at {rupees(c.budget)}</button>}
            <button type="button" className="button-secondary" onClick={() => { setError(null); setMode("terms"); }}>Offer different terms</button></div>}</section>}
    {canSend && mode === "terms" && <form method="post" className="rcl-card" onSubmit={offer}><h2>Offer different terms</h2><fieldset disabled={busy} className="rcl-plain"><div className="rcl-fields">
      <label>Your price in ₹<input type="number" inputMode="decimal" required min={1} step="1" value={v.price} onChange={e => setV({...v, price: e.target.value})}/><small>The requester offered {rupees(c.budget)}.</small></label>
      <div className="rcl-wide rcl-field"><DayPicker label="Date you can do it" day={v.available_on} onChange={x => setV({...v, available_on: x})} min={today} max={yearAhead}
          anyLabel="Same as asked" open={dateOpen} onToggle={() => setDateOpen(o => !o)}/>
        <small>{c.preferred_date ? `They asked for ${day(c.preferred_date)}.` : "They are flexible."}</small></div></div>
      <div className="rcl-choices" role="group" aria-label="Your price includes"><p className="rcl-legend">Your price includes</p>
        <div className="rcl-chips">{Object.entries(c.included_options).map(([key, label]) => <label key={key} className="rcl-chip"><input type="checkbox" checked={v.included.includes(key)}
          onChange={() => setV({...v, included: v.included.includes(key) ? v.included.filter(x => x !== key) : [...v.included, key]})}/>{label}</label>)}</div></div>
      <label>Short note <span className="muted">(optional)</span><textarea rows={2} maxLength={200} value={v.note} onChange={e => setV({...v, note: e.target.value})}/>
        <small>Up to 200 characters. Phone numbers, emails, links and messaging apps are not allowed: contact details are exchanged when you are chosen. {200 - v.note.length} left.</small></label>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Sending…" : "Send my terms"}</button><button type="button" className="button-secondary" onClick={() => { setError(null); setMode("choose"); }}>Cancel</button></div></fieldset></form>}
    <History events={c.history}/></>;
}

/** One reply to the requester's rating, shown under it on your profile. */
function ReplyForm({caseId, onDone}: {caseId: string; onDone: (x: unknown) => void}) {
  const [text, setText] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  async function send(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { onDone(await api.request(`/reclaim/portal/work/${caseId}/review/reply`, "POST", {reply: text})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <form method="post" className="rcl-plain" onSubmit={e => void send(e)}><fieldset disabled={busy} className="rcl-plain">
    <label>Your reply <span className="muted">(once; shown on your profile)</span><textarea required rows={2} minLength={5} maxLength={1000} value={text} onChange={e => setText(e.target.value)}/></label>
    <Problem error={error}/><div><button className="button-secondary">{busy ? "Sending…" : "Reply"}</button></div></fieldset></form>;
}
