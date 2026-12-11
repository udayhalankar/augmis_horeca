"use client";
/* RECLAIM requests (asking for a service): my requests, a new or changed request, and one request with the responses to choose from. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams, useRouter} from "next/navigation";
import {ArrowLeft, CalendarDays, CheckCircle2, MapPin, Phone, Plus} from "lucide-react";
import {api} from "@/lib/api";
import {PortalFrame, Problem, day, rupees, usePortal} from "./portal";

export type CaseSummary = {id: string; code: string; status: string; status_text: string; service: string; service_id: string; category: string; model: "commission" | "subscription";
  city: string; city_id: string; title: string; details: string; locality: string; preferred_date: string | null; budget: string | null; published_at: string | null; created_at: string};
type Response = {id: string; provider: string; provider_city: string; price: string; message: string; available_on: string | null; status: string; created_at: string;
  contact?: {name: string; phone: string; email: string}};
type Mine = CaseSummary & {address: string; contact_phone: string; flags: string[]; review_note: string; version: number; payment_pending: boolean; responses: Response[]};
const tone = (s: string) => s === "open" ? "is-on" : s === "in_review" || s === "returned" ? "is-wait" : s === "accepted" || s === "closed" ? "is-good" : "";
export const StatusPill = ({c}: {c: {status: string; status_text: string}}) => <span className={`rcl-pill ${tone(c.status)}`}>{c.status_text}</span>;

export function CaseCard({c, href, extra}: {c: CaseSummary; href: string; extra?: React.ReactNode}) {
  return <Link href={href} className="rcl-card rcl-case"><header><span className="rcl-eyebrow">{c.service}</span><StatusPill c={c}/></header><h3>{c.title}</h3>
    <p className="rcl-meta"><MapPin aria-hidden="true"/>{c.locality}, {c.city}{c.preferred_date && <><CalendarDays aria-hidden="true"/>{day(c.preferred_date)}</>}</p>{extra}</Link>;
}

export function ReclaimRequests() { return <PortalFrame><RequestsPage/></PortalFrame>; }

function RequestsPage() {
  const {me} = usePortal(); const [items, setItems] = useState<(CaseSummary & {responses: number})[] | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { void api.request<{items: (CaseSummary & {responses: number})[]}>("/reclaim/portal/requests").then(r => setItems(r.items)).catch(setError); }, []);
  return <><div className="rcl-title"><h1>My requests</h1>{me.can_request && me.is_open && <Link className="button-primary" href="/reclaim-portal/requests/new"><Plus aria-hidden="true"/>Ask for a service</Link>}</div>
    <Problem error={error}/>{!items && !error && <p>Loading…</p>}
    {items && !items.length && <section className="rcl-card rcl-empty"><p>You have not asked for anything yet.</p>{me.can_request && me.is_open && <Link className="button-primary" href="/reclaim-portal/requests/new">Ask for a service</Link>}</section>}
    <div className="rcl-stack">{items?.map(c => <CaseCard key={c.id} c={c} href={`/reclaim-portal/requests/${c.id}`} extra={<p className="rcl-meta">{c.responses === 1 ? "1 response" : `${c.responses} responses`}</p>}/>)}</div></>;
}

type Form = {service_id: string; city_id: string; title: string; details: string; locality: string; address: string; contact_phone: string; preferred_date: string; budget: string};

export function ReclaimNewRequest() { return <PortalFrame><RequestForm/></PortalFrame>; }
export function ReclaimEditRequest() { return <PortalFrame><RequestForm edit/></PortalFrame>; }

function RequestForm({edit}: {edit?: boolean}) {
  const {me} = usePortal(); const router = useRouter(); const {id} = useParams<{id?: string}>();
  const [v, setV] = useState<Form>({service_id: "", city_id: "", title: "", details: "", locality: "", address: "", contact_phone: "", preferred_date: "", budget: ""});
  const [version, setVersion] = useState(0); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!edit || !id) return;
    void api.request<Mine>(`/reclaim/portal/requests/${id}`).then(c => { setV({service_id: c.service_id, city_id: c.city_id, title: c.title, details: c.details, locality: c.locality, address: c.address,
      contact_phone: c.contact_phone, preferred_date: c.preferred_date || "", budget: c.budget || ""}); setVersion(c.version); }).catch(setError);
  }, [edit, id]);
  const service = me.services.find(s => s.id === v.service_id);
  const groups = Object.entries(me.categories).map(([key, label]) => [label, me.services.filter(s => s.category === key)] as const).filter(([, list]) => list.length);
  const field = (key: keyof Form) => ({value: v[key], onChange: (e: {target: {value: string}}) => setV({...v, [key]: e.target.value})});
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    const body = {...v, preferred_date: v.preferred_date || null, budget: v.budget || null};
    try {
      const c = edit ? await api.request<Mine>(`/reclaim/portal/requests/${id}`, "PUT", {...body, version}) : await api.request<Mine>("/reclaim/portal/requests", "POST", body);
      router.replace(`/reclaim-portal/requests/${c.id}`);
    } catch (x) { setError(x); setBusy(false); }
  }
  const today = new Date().toISOString().slice(0, 10);
  return <><Link className="button-text rcl-back" href={edit ? `/reclaim-portal/requests/${id}` : "/reclaim-portal/requests"}><ArrowLeft aria-hidden="true"/>Back</Link>
    <h1>{edit ? "Change your request" : "Ask for a service"}</h1>{!edit && <p className="muted">Posting is free. Checked providers in your city see it and send you a price; you choose one.</p>}
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <fieldset className="rcl-section"><legend>What do you need?</legend>
        <label>Service<select required {...field("service_id")}><option value="">Choose a service</option>{groups.map(([label, list]) => <optgroup key={label} label={label}>{list.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</optgroup>)}</select>
          {service && <small>{service.description}{service.model === "subscription" ? " You pay the provider directly; RECLAIM charges you nothing." : " You pay through RECLAIM; the provider is paid when you approve the work."}</small>}</label>
        <label>Short title<input required minLength={5} maxLength={120} placeholder={service?.category === "ancestral" ? "e.g. Shraddh for my father at Trimbakeshwar" : "e.g. Collect papers from our office"} {...field("title")}/></label>
        <label>Details<textarea required rows={5} minLength={20} maxLength={3000} {...field("details")}/><small>What should be done, for whom, and anything the provider should bring or know. Do not put phone numbers here.</small></label>
        {service && <details className="rcl-rules"><summary>Safety rules for this service</summary><ul>{service.rules.map(r => <li key={r}>{r}</li>)}</ul></details>}
      </fieldset>
      <fieldset className="rcl-section"><legend>Where and when</legend><div className="rcl-fields">
        <label>City<select required {...field("city_id")}><option value="">Choose a city</option>{me.cities.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Area or temple<input required minLength={2} maxLength={120} placeholder="e.g. Trimbakeshwar, or Kothrud" {...field("locality")}/><small>Providers see this.</small></label>
        <label className="rcl-wide">Exact address<textarea rows={2} maxLength={500} {...field("address")}/><small>Only the provider you choose sees it.</small></label>
        <label>Your mobile number<input required type="tel" inputMode="tel" maxLength={16} {...field("contact_phone")}/><small>Only the provider you choose sees it.</small></label>
        <label>Preferred date<input type="date" min={today} {...field("preferred_date")}/></label>
        <label>Budget in ₹ <span className="muted">(optional)</span><input type="number" inputMode="decimal" min={0} step="1" {...field("budget")}/></label>
      </div></fieldset>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Sending…" : edit ? "Save and send" : "Post request"}</button></div>
    </fieldset></form></>;
}

export function ReclaimRequest() { return <PortalFrame><RequestPage/></PortalFrame>; }

function RequestPage() {
  const {id} = useParams<{id: string}>(); const [c, setC] = useState<Mine | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [confirm, setConfirm] = useState("");
  const load = useCallback(() => api.request<Mine>(`/reclaim/portal/requests/${id}`).then(setC).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function act(path: string, body: unknown = {}) {
    setBusy(true); setError(null);
    try { setC(await api.request<Mine>(`/reclaim/portal/requests/${id}/${path}`, "POST", body)); setConfirm(""); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const back = <Link className="button-text rcl-back" href="/reclaim-portal/requests"><ArrowLeft aria-hidden="true"/>My requests</Link>;
  if (!c) return <>{back}<Problem error={error}/>{!error && <p>Loading…</p>}</>;
  const chosen = c.responses.find(r => r.status === "accepted");
  const waiting = c.responses.filter(r => r.status === "sent");
  const canChange = ["in_review", "returned"].includes(c.status) || (c.status === "open" && !c.responses.some(r => r.status === "sent"));
  return <>{back}<div className="rcl-title"><div><p className="rcl-eyebrow">{c.code} · {c.service}</p><h1>{c.title}</h1></div><StatusPill c={c}/></div>
    <Problem error={error}/>
    {c.status === "in_review" && <p className="rcl-note">RECLAIM is checking this request before providers see it{c.flags.length ? `: ${c.flags.join(" ")}` : "."}</p>}
    {c.status === "returned" && <div className="rcl-status is-returned" role="status"><div><strong>RECLAIM asked you to change this request.</strong>{c.review_note && <p>“{c.review_note}”</p>}</div></div>}
    {c.status === "rejected" && <div className="rcl-status is-rejected" role="status"><div><strong>RECLAIM did not accept this request.</strong>{c.review_note && <p>“{c.review_note}”</p>}</div></div>}
    {chosen && <section className="rcl-card rcl-chosen"><h2><CheckCircle2 aria-hidden="true"/>You chose {chosen.provider}</h2><p>{rupees(chosen.price)}{chosen.available_on && ` · ${day(chosen.available_on)}`}</p>
      {chosen.contact ? <p className="rcl-contact"><Phone aria-hidden="true"/><a href={`tel:+91${chosen.contact.phone}`}>{chosen.contact.name}: {chosen.contact.phone}</a> · <a href={`mailto:${chosen.contact.email}`}>{chosen.contact.email}</a></p>
        : c.payment_pending ? <p className="muted">Next: a secured payment through RECLAIM. Contact details are exchanged once it is paid. (Payments arrive in the next RECLAIM release.)</p> : null}
      {c.model === "subscription" && <p className="muted">Pay {chosen.provider} directly as you agree. RECLAIM takes nothing from this.</p>}
      {c.status === "accepted" && c.model === "subscription" && <button type="button" className="button-secondary" disabled={busy} onClick={() => void act("close")}>Mark as done</button>}</section>}
    {c.status === "open" && <section className="rcl-card"><h2>Responses</h2>
      {!waiting.length ? <p className="muted">No responses yet. Providers in {c.city} can see your request; if nobody answers soon, it is shown in nearby cities too.</p>
        : <ul className="rcl-responses">{waiting.map(r => <li key={r.id}><div><strong>{r.provider}</strong><small>{r.provider_city}{r.available_on && ` · can do it on ${day(r.available_on)}`}</small><p>{r.message}</p></div>
            <div className="rcl-offer"><strong>{rupees(r.price)}</strong>{confirm === r.id ? <span className="rcl-confirm">Choose {r.provider}?<button type="button" className="button-primary" disabled={busy} onClick={() => void act("accept", {response_id: r.id, version: c.version})}>Yes, choose</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
              : <button type="button" className="button-primary" onClick={() => setConfirm(r.id)}>Choose {r.provider}</button>}</div></li>)}</ul>}</section>}
    <section className="rcl-card"><h2>Your request</h2><dl className="rcl-facts">
      {([["Service", c.service], ["Where", `${c.locality}, ${c.city}`], ["Exact address", c.address || "—"], ["Your mobile", c.contact_phone], ["Preferred date", c.preferred_date ? day(c.preferred_date) : "Flexible"],
        ["Budget", rupees(c.budget)], ["Details", c.details]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
      <div className="rcl-row">{canChange && <Link className="button-secondary" href={`/reclaim-portal/requests/${c.id}/edit`}>Change</Link>}
        {["open", "in_review", "returned"].includes(c.status) && (confirm === "cancel" ? <span className="rcl-confirm">Cancel this request?<button type="button" className="button-text danger" disabled={busy} onClick={() => void act("cancel")}>Yes, cancel</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
          : <button type="button" className="button-text danger" onClick={() => setConfirm("cancel")}>Cancel request</button>)}</div></section></>;
}
