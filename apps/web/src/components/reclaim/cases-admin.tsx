"use client";
/* RECLAIM › Requests (staff): requests the automatic rules flagged wait here; staff publish, return or reject them. Every request can be looked at, for complaints. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, Search, TriangleAlert} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {FileList, PaymentFacts, type Job} from "./job";
import {History, type Event} from "./history";
import {careFacts, type Care} from "./requests";
import "./reclaim.css";

type Status = "in_review" | "open" | "returned" | "rejected" | "accepted" | "delivered" | "disputed" | "closed" | "cancelled";
type Row = {id: string; code: string; status: Status; status_text: string; service: string; city: string; locality: string; title: string; created_at: string; flags: string[]; requester: string};
type List = {items: Row[]; total: number; page: number; page_size: number; counts: Partial<Record<Status, number>>};
const TABS: [Status | "all", string][] = [["in_review", "To check"], ["open", "Open"], ["accepted", "In progress"], ["delivered", "Awaiting approval"], ["disputed", "In dispute"], ["returned", "Returned"], ["closed", "Done"], ["rejected", "Rejected"], ["cancelled", "Cancelled"], ["all", "All"]];
const date = (x?: string | null) => x ? new Date(x).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"}) : "—";
const rupees = (x?: string | null) => x ? `₹${Number(x).toLocaleString("en-IN")}` : "—";
const Pill = ({r}: {r: {status: Status; status_text: string}}) => <span className={`rcl-pill ${r.status === "open" ? "is-on" : r.status === "in_review" ? "is-wait" : ""}`}>{r.status_text}</span>;

export function ReclaimCasesAdmin() {
  const [tab, setTab] = useState<Status | "all">("in_review"); const [q, setQ] = useState(""); const [search, setSearch] = useState(""); const [page, setPage] = useState(1);
  const [data, setData] = useState<List | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { let live = true;
    void api.request<List>(`/reclaim/admin/cases?${new URLSearchParams({status: tab, q: search, page: String(page)})}`).then(x => { if (live) { setData(x); setError(null); } }).catch((e: unknown) => { if (live) setError(e); });
    return () => { live = false; }; }, [tab, search, page]);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const total = data ? Object.values(data.counts).reduce((a, b) => a + (b || 0), 0) : 0;
  return <div className="rcl">
    <div className="page-heading"><div><p className="eyebrow">SevaSutra</p><h1>Requests</h1><p className="muted">Requests go live at once unless an automatic rule flags them. Flagged requests wait here.</p></div></div>
    <div className="rcl-tabs" role="tablist" aria-label="Requests">{TABS.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setPage(1); }}>
      {label}<span className="rcl-count">{key === "all" ? total : data?.counts[key] || 0}</span></button>)}</div>
    <form className="rcl-filters" role="search" onSubmit={e => { e.preventDefault(); setSearch(q.trim()); setPage(1); }}>
      <label className="rcl-search"><Search aria-hidden="true"/><span className="sr-only">Search requests</span><input type="search" placeholder="Reference or title" value={q} onChange={e => setQ(e.target.value)}/></label>
      <button className="button-secondary">Search</button></form>
    <ErrorMessage error={error}/>
    <section className="rcl-card"><div className="table-scroll"><table className="rcl-table"><thead><tr><th>Request</th><th>Service</th><th>Where</th><th>Asked by</th><th>Posted</th><th>Status</th></tr></thead>
      <tbody>{data?.items.map(r => <tr key={r.id}><td><Link href={`/reclaim/cases/${r.id}`}><strong>{r.title}</strong></Link><small>{r.code}{r.flags.length > 0 && ` · ${r.flags.length} flag${r.flags.length > 1 ? "s" : ""}`}</small></td>
        <td>{r.service}</td><td>{r.locality}, {r.city}</td><td>{r.requester}</td><td>{date(r.created_at)}</td><td><Pill r={r}/></td></tr>)}
        {data && !data.items.length && <tr><td colSpan={6} className="muted">{tab === "in_review" ? "Nothing is waiting to be checked." : "No requests here."}</td></tr>}
        {!data && !error && <tr><td colSpan={6} className="muted">Loading…</td></tr>}</tbody></table></div>
      {pages > 1 && <div className="rcl-pager"><button type="button" className="button-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {pages}</span><button type="button" className="button-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>}</section>
  </div>;
}

type Place = {lat: string; lng: string; accuracy: number; at?: string; map: string};
type Detail = Omit<Row, "requester"> & Care & {details: string; address: string; contact_phone: string; preferred_date: string | null; budget: string | null; model: string; review_note: string; version: number; can_review: boolean; job: Job | null; history: Event[];
  places: {posted_from: Place | null; service_started_at: string | null; provider_last: Place | null; provider_points: number};
  requester: {id: string; code: string; name: string}; responses: {id: string; provider: string; provider_city: string; price: string; kind: string; note: string; included: string[]; status: string; created_at: string}[]};

export function ReclaimCaseAdmin() {
  const {id} = useParams<{id: string}>(); const [d, setD] = useState<Detail | null>(null); const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState("");
  const [action, setAction] = useState<"approve" | "return" | "reject" | "">(""); const [note, setNote] = useState(""); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.request<Detail>(`/reclaim/admin/cases/${id}`).then(setD).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function decide(e: FormEvent) {
    e.preventDefault(); if (!d || !action) return; setBusy(true); setError(null);
    try { setD(await api.request<Detail>(`/reclaim/admin/cases/${id}/decision`, "POST", {action, note: note.trim(), version: d.version})); setNotice("Decision saved."); setAction(""); setNote(""); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  const back = <Link href="/reclaim/cases" className="button-text rcl-back"><ArrowLeft aria-hidden="true"/>All requests</Link>;
  if (!d) return <div className="rcl">{back}<ErrorMessage error={error}/>{!error && <p className="muted">Loading…</p>}</div>;
  return <div className="rcl">{back}
    <div className="page-heading"><div><p className="eyebrow">SevaSutra · {d.code} · {d.service}</p><h1>{d.title}</h1></div><Pill r={d}/></div>
    {notice && <p role="status" className="success-notice">{notice}</p>}<ErrorMessage error={error}/>
    {d.flags.length > 0 && <div className="rcl-warn"><TriangleAlert aria-hidden="true"/><div><strong>Why it was flagged</strong><ul>{d.flags.map(f => <li key={f}>{f}</li>)}</ul></div></div>}
    <div className="rcl-columns"><div className="rcl-stack">
      <section className="rcl-card"><h2>Request</h2><dl className="rcl-facts">
        {([["Asked by", `${d.requester.name} (${d.requester.code})`], ["Where", `${d.locality}, ${d.city}`], ["Exact address", d.address || "—"], ["Mobile", d.contact_phone],
          ...(d.starts_at ? careFacts(d) : [["Preferred date", d.preferred_date || "Flexible"]]), ["Budget", rupees(d.budget)], ["Pricing", d.model === "subscription" ? "Provider subscription; through SevaSutra, no commission" : "Through SevaSutra, with commission"],
          ["Details", d.details]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
        <p><Link href={`/reclaim/accounts/${d.requester.id}`}>Open the requester&apos;s account</Link></p></section>
      <section className="rcl-card"><h2>Responses</h2>{d.responses.length ? <ul className="rcl-people">{d.responses.map(r => <li key={r.id}><strong>{r.provider} · {rupees(r.price)}</strong><small>{r.provider_city} · {r.kind === "accept" ? "accepted as posted" : "different terms"} · {r.status} · {date(r.created_at)}</small>{r.included.length > 0 && <small>Includes: {r.included.join(", ")}</small>}{r.note && <p>“{r.note}”</p>}</li>)}</ul>
        : <p className="muted">No responses.</p>}</section>
    </div><div className="rcl-stack">
      {d.can_review && d.status === "in_review" && <form className="rcl-card" onSubmit={e => void decide(e)}><h2>Decision</h2><fieldset disabled={busy} className="rcl-plain">
        <div className="rcl-choices" role="radiogroup" aria-label="Decision">{([["approve", "Publish", "Providers can see it and respond."], ["return", "Return to the requester", "They change it and send it again. They see your reason."],
          ["reject", "Reject", "It is not published. They see your reason."]] as const).map(([key, label, help]) =>
          <label key={key} className="rcl-choice"><input type="radio" name="action" checked={action === key} onChange={() => setAction(key)}/><span><strong>{label}</strong><small>{help}</small></span></label>)}</div>
        {action && <label>{action === "approve" ? "Note (optional)" : "Reason (they see this)"}<textarea rows={3} maxLength={1000} minLength={action === "approve" ? 0 : 10} required={action !== "approve"} value={note} onChange={e => setNote(e.target.value)}/></label>}
        <div className="form-actions"><button className="button-primary" disabled={!action}>{busy ? "Saving…" : "Save decision"}</button></div></fieldset></form>}
      {d.review_note && <p className="rcl-note">Decision note: “{d.review_note}”</p>}
      {d.job?.payment && <section className="rcl-card"><h2>Payment</h2><PaymentFacts p={d.job.payment} side="staff"/>{d.job.payment.method === "simulated" && <p className="muted">Simulated: no money moved.</p>}</section>}
      {d.job?.dispute && <section className="rcl-card"><h2>Dispute {d.job.dispute.code}</h2><p>{d.job.dispute.status_text}. Raised by the {d.job.dispute.raised_by}: “{d.job.dispute.reason}”</p>
        {d.job.dispute.decision && <p>Decision: “{d.job.dispute.decision}”</p>}<p><Link href="/reclaim/disputes">Open disputes</Link></p></section>}
      {d.job && d.job.files.length > 0 && <section className="rcl-card"><h2>Proof and evidence</h2><FileList files={d.job.files} base={`/api/reclaim/admin/cases/${d.id}/files`}/></section>}
      <section className="rcl-card"><h2>Locations</h2><dl className="rcl-facts">
        <div><dt>Posted from</dt><dd>{d.places.posted_from ? <a href={d.places.posted_from.map} target="_blank" rel="noopener noreferrer">Open map{d.places.posted_from.accuracy ? ` (±${d.places.posted_from.accuracy} m)` : ""}</a> : "Not shared"}</dd></div>
        <div><dt>Provider during the service</dt><dd>{d.places.provider_last ? <><a href={d.places.provider_last.map} target="_blank" rel="noopener noreferrer">Last position</a> · {new Date(d.places.provider_last.at || "").toLocaleString("en-IN")} · {d.places.provider_points} points</> : d.places.service_started_at ? "Started; no position yet" : "Not started"}</dd></div></dl>
        <p className="muted">Kept for safety and fraud checks. Requesters see the provider&apos;s position only while the service runs.</p></section>
      <History events={d.history}/>
    </div></div></div>;
}
